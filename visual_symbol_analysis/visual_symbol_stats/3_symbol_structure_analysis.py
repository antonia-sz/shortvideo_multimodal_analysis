"""
脚本名称：symbol_structure_analysis.py
功能说明：视觉符号结构分析工具（视频级聚合统计）

主要功能：
1. 从帧级识别结果聚合到视频级，计算每个视频的主导符号
2. 统计主导一级类在视频中的分布情况
3. 提取每个视频的Top3主导二级符号（含帧数、占比）
4. 分析二级符号的共现关系（哪些符号经常同时出现）
5. 输出代表性视频样例供内容分析

核心概念：
- 主导符号：某符号在视频中出现帧数占比 >= 阈值（默认5%）
- 共现分析：以视频为单位，统计不同符号共同出现的频次

配置项：
- INPUT_CSV: 帧级识别结果 CSV 文件
- OUTPUT_XLSX: 输出 Excel 文件
- DOM_MIN_RATIO: 主导符号判定阈值

输出：Excel 文件，包含多个Sheet（主导分布、视频Top3、代表样例、共现分析等）
"""

import pandas as pd
import ast
import re
from pathlib import Path
from itertools import combinations

# =========================
# 1) 配置区（改这里）
# =========================
INPUT_CSV = r"./input/frame_recognition_results.csv"      # 请修改为实际路径
OUTPUT_XLSX = r"./output/symbol_structure_analysis.xlsx"   # 请修改为实际路径

COL_VIDEO_ID = "video_id"
COL_FRAME_PATH = "frame_path"      # 若没有也能跑（但建议有）
COL_LEVEL2 = "level2_symbols"

SEP_L1_L2 = " - "                  # 一级 - 二级 分隔符（你的体系）
DOM_MIN_RATIO = 0.05               # 主导规则：>=5%
TOP_N_VIDEO_L2 = 3                 # 每条视频主导二级符号Top3
TOP_K_EXAMPLE_PER_L1 = 5           # 每个主导一级类选TopK条代表性视频
TOP_N_COOC = 10                    # 共现TopN符号对

# 是否输出“一级类共现”（默认False，避免重复）
EXPORT_LEVEL1_COOC = False
TOP_N_L1_COOC = 10

# =========================
# 2) 工具函数：解析 list 字段
# =========================
def parse_list_cell(x):
    if x is None or pd.isna(x):
        return []
    if isinstance(x, list):
        return x
    s = str(x).strip()
    if s in ("", "[]", "nan", "None", "null"):
        return []
    try:
        v = ast.literal_eval(s)
        return v if isinstance(v, list) else []
    except Exception:
        return []

# =========================
# 3) 清洗：规范化字符串
# =========================
def normalize_text(s: str) -> str:
    if s is None:
        return ""
    s = str(s)
    s = s.replace("（", "(").replace("）", ")")
    s = s.replace("—", "-").replace("–", "-").replace("－", "-")
    s = re.sub(r"\s+", " ", s).strip()
    return s

def clean_level1(l1: str) -> str:
    l1 = normalize_text(l1)
    if not l1:
        return ""
    # 去除开头编号：(26)xxx / 26)xxx
    l1 = re.sub(r"^[\(]?\s*\d+\s*[\)]\s*", "", l1)
    l1 = re.sub(r"^\d+\)\s*", "", l1)
    return l1.strip()

def split_level1_level2(label: str):
    raw = normalize_text(label)
    if not raw:
        return ("", "")
    if SEP_L1_L2 in raw:
        l1, l2 = raw.split(SEP_L1_L2, 1)
    else:
        parts = re.split(r"\s-\s", raw, maxsplit=1)
        if len(parts) == 2:
            l1, l2 = parts
        else:
            return ("", raw.strip())
    l1 = clean_level1(l1)
    l2 = normalize_text(l2).strip()
    return (l1, l2)

# =========================
# 4) 读取数据
# =========================
df = pd.read_csv(INPUT_CSV, encoding="gbk")

for col in [COL_VIDEO_ID, COL_LEVEL2]:
    if col not in df.columns:
        raise KeyError(f"CSV缺少列：{col}。当前列：{list(df.columns)}")

has_frame_path = COL_FRAME_PATH in df.columns

# 帧总数 / 视频总数
total_frames = len(df)
unique_videos = df[COL_VIDEO_ID].nunique(dropna=True)

# 解析 level2_symbols 列表
df["level2_list_raw"] = df[COL_LEVEL2].apply(parse_list_cell)

# =========================
# 5) 建立“帧-符号”展开表（用于视频聚合）
# =========================
cols = [COL_VIDEO_ID, "level2_list_raw"]
if has_frame_path:
    cols.append(COL_FRAME_PATH)

exp = df[cols].explode("level2_list_raw")
exp = exp.dropna(subset=["level2_list_raw"])
exp["raw_label"] = exp["level2_list_raw"].astype(str).str.strip()
exp = exp[exp["raw_label"] != ""]

# 拆一级/二级 + 清洗
tmp = exp["raw_label"].apply(lambda x: pd.Series(split_level1_level2(x), index=["level1", "level2"]))
exp = pd.concat([exp[[COL_VIDEO_ID] + ([COL_FRAME_PATH] if has_frame_path else []) + ["raw_label"]], tmp], axis=1)
exp = exp[exp["level2"].astype(str).str.strip() != ""]

# 附：清洗映射样例
clean_map_sample = exp[["raw_label", "level1", "level2"]].drop_duplicates().head(120).reset_index(drop=True)

# =========================
# 6) 3.1 主导符号（视频级）
# =========================
# 每个视频总帧数（以CSV帧行数为准）
video_total_frames = df.groupby(COL_VIDEO_ID).size().rename("video_total_frames").reset_index()

# 每个视频-二级符号出现帧数：
# 关键：同一帧里若同一符号重复出现，应只算1次。
# 如果有 frame_path，则按 (video_id, frame_path, level2) 去重更严谨
if has_frame_path:
    exp_dedup = exp.drop_duplicates(subset=[COL_VIDEO_ID, COL_FRAME_PATH, "level2"])
else:
    exp_dedup = exp.drop_duplicates(subset=[COL_VIDEO_ID, "level2"])  # 退化口径：按视频去重（会低估帧数）

video_l2_frames = (
    exp_dedup.groupby([COL_VIDEO_ID, "level2"])
    .size()
    .rename("frames_with_symbol")
    .reset_index()
)

# 合并总帧数，计算占比
video_l2_frames = video_l2_frames.merge(video_total_frames, on=COL_VIDEO_ID, how="left")
video_l2_frames["ratio_in_video"] = video_l2_frames["frames_with_symbol"] / video_l2_frames["video_total_frames"]

# 标记是否“主导”
video_l2_frames["is_dominant"] = video_l2_frames["ratio_in_video"] >= DOM_MIN_RATIO

# 每条视频Top3二级符号（按 frames_with_symbol 排序）
video_top3 = (
    video_l2_frames.sort_values([COL_VIDEO_ID, "frames_with_symbol", "ratio_in_video"], ascending=[True, False, False])
    .groupby(COL_VIDEO_ID, as_index=False, group_keys=False)
    .head(TOP_N_VIDEO_L2)
    .reset_index(drop=True)
)

# 给Top3补一级类字段
video_top3[["level1", "level2_clean"]] = video_top3["level2"].apply(
    lambda s: pd.Series(split_level1_level2(s), index=["level1", "level2_clean"])
)

# 每条视频主导一级类：取 Top1 二级符号对应的一级类
video_top1 = (
    video_top3.sort_values([COL_VIDEO_ID, "frames_with_symbol", "ratio_in_video"], ascending=[True, False, False])
    .groupby(COL_VIDEO_ID, as_index=False, group_keys=False)
    .head(1)
    .reset_index(drop=True)
)

video_dominant_level1 = video_top1[[COL_VIDEO_ID, "level1"]].rename(columns={"level1": "dominant_level1"})

# 表F：每条视频Top3主导二级符号摘要
def pack_top3(subdf):
    items = []
    for _, r in subdf.iterrows():
        tag = "主导" if bool(r["is_dominant"]) else "次要"
        items.append(f"{r['level2']}（{tag}；{int(r['frames_with_symbol'])}帧；{r['ratio_in_video']:.1%}）")
    return "；".join(items)

tableF = (
    video_top3.groupby(COL_VIDEO_ID)
    .apply(pack_top3)
    .reset_index(name="dominant_level2_top3")
    .merge(video_dominant_level1, on=COL_VIDEO_ID, how="left")
    .merge(video_total_frames, on=COL_VIDEO_ID, how="left")
)

# 表E：主导一级类分布（视频占比）
tableE = (
    tableF["dominant_level1"].value_counts(dropna=False)
    .rename_axis("主导一级类")
    .reset_index(name="视频数")
)
tableE["占比"] = tableE["视频数"] / unique_videos if unique_videos else 0.0

# 表F2：每个主导一级类的代表性视频例子（TopK，按Top1符号占比排序）
examples = video_top1.copy()
examples = examples.merge(video_dominant_level1, on=COL_VIDEO_ID, how="left")
examples = examples.rename(columns={
    "level2": "top1_level2_symbol",
    "frames_with_symbol": "top1_frames",
    "ratio_in_video": "top1_ratio"
})

tableF2 = (
    examples.sort_values(["dominant_level1", "top1_ratio"], ascending=[True, False])
    .groupby("dominant_level1", as_index=False, group_keys=False)
    .head(TOP_K_EXAMPLE_PER_L1)
    .reset_index(drop=True)
)

# =========================
# 7) 3.2 二级符号共现（视频级 pair）
# =========================
# 每个视频内出现过哪些二级符号（去重）
video_to_symbols = (
    exp[[COL_VIDEO_ID, "level2"]]
    .drop_duplicates()
    .groupby(COL_VIDEO_ID)["level2"]
    .apply(list)
)

pair_counter = {}

for vid, syms in video_to_symbols.items():
    # 同一视频内两两组合
    syms_sorted = sorted(set([s for s in syms if str(s).strip() != ""]))
    for a, b in combinations(syms_sorted, 2):
        pair = (a, b)
        pair_counter[pair] = pair_counter.get(pair, 0) + 1  # 计“视频数”

tableG = (
    pd.DataFrame(
        [{"符号A": k[0], "符号B": k[1], "共同出现视频数": v} for k, v in pair_counter.items()]
    )
    .sort_values("共同出现视频数", ascending=False)
    .head(TOP_N_COOC)
    .reset_index(drop=True)
)

# 额外：补充符号对的一级类信息（便于你解释“叙事路径”）
def get_l1(s):
    return split_level1_level2(s)[0]

tableG["符号A_一级类"] = tableG["符号A"].apply(get_l1)
tableG["符号B_一级类"] = tableG["符号B"].apply(get_l1)

# （可选）一级类共现
tableG_L1 = pd.DataFrame()
if EXPORT_LEVEL1_COOC:
    video_to_l1 = (
        exp[[COL_VIDEO_ID, "level1"]]
        .dropna()
        .drop_duplicates()
        .groupby(COL_VIDEO_ID)["level1"]
        .apply(list)
    )
    l1_pair_counter = {}
    for vid, l1s in video_to_l1.items():
        l1s_sorted = sorted(set([x for x in l1s if str(x).strip() != ""]))
        for a, b in combinations(l1s_sorted, 2):
            pair = (a, b)
            l1_pair_counter[pair] = l1_pair_counter.get(pair, 0) + 1
    tableG_L1 = (
        pd.DataFrame(
            [{"一级类A": k[0], "一级类B": k[1], "共同出现视频数": v} for k, v in l1_pair_counter.items()]
        )
        .sort_values("共同出现视频数", ascending=False)
        .head(TOP_N_L1_COOC)
        .reset_index(drop=True)
    )

# =========================
# 8) 输出Excel
# =========================
out = Path(OUTPUT_XLSX)
out.parent.mkdir(parents=True, exist_ok=True)

with pd.ExcelWriter(out, engine="openpyxl") as writer:
    tableE.to_excel(writer, sheet_name="表E_主导一级类分布", index=False)
    tableF.to_excel(writer, sheet_name="表F_每条视频主导Top3", index=False)
    tableF2.to_excel(writer, sheet_name="表F2_代表性视频样例", index=False)
    tableG.to_excel(writer, sheet_name="表G_二级符号共现Top10", index=False)
    if EXPORT_LEVEL1_COOC:
        tableG_L1.to_excel(writer, sheet_name="可选_一级类共现Top10", index=False)
    clean_map_sample.to_excel(writer, sheet_name="附_清洗映射样例", index=False)

print("✅ 完成！（三）符号结构分析统计已输出：", out)
print("基本信息：")
print(" - 视频数：", unique_videos)
print(" - 总帧数：", total_frames)
print(" - 主导阈值：", f">={DOM_MIN_RATIO:.0%}")
print(" - 共现TopN：", TOP_N_COOC)
