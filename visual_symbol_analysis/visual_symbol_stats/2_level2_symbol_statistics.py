"""
脚本名称：level2_symbol_statistics.py
功能说明：二级视觉符号细粒度分布统计工具

主要功能：
1. 统计二级符号的出现频次、占比和TopN排名
2. 计算符号分布集中度（Top1/3/5/10/20累计占比）
3. 分析每个一级类下的二级符号分布
4. 统计二级符号的视频覆盖率
5. 提取每个二级符号的代表性物象/关键词
6. 对原始标签进行清洗和规范化

配置项：
- INPUT_CSV: 帧级识别结果 CSV 文件
- OUTPUT_XLSX: 输出 Excel 文件
- TOP_N_OVERALL: 总体TopN二级符号数量
- TOP_K_PER_L1: 每个一级类下TopK二级符号数量

输出：Excel 文件，包含多个Sheet（TopN排名、集中度、分类统计、代表物象等）
"""

import pandas as pd
import ast
import re
from pathlib import Path

# =========================
# 1) 配置区：改路径即可
# =========================
INPUT_CSV = r"./input/frame_recognition_results.csv"          # 请修改为实际路径
OUTPUT_XLSX = r"./output/level2_symbol_statistics.xlsx"       # 请修改为实际路径

COL_VIDEO_ID = "video_id"
COL_LEVEL2 = "level2_symbols"
COL_KEYWORDS = "matched_keywords"
COL_FRAME_PATH = "frame_path"  # 有则用，没有也能跑

SEP_L1_L2 = " - "

TOP_N_OVERALL = 30          # 总体TopN二级符号
TOP_K_PER_L1 = 15           # 每个一级类下TopK二级符号
TOP_KW_PER_L2 = 8           # 每个二级符号输出Top-N代表性物象（关键词）
TOP_KW_PER_L1_L2 = 6        # 每个(一级类,二级符号)输出Top-N代表性物象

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
        if isinstance(v, list):
            return [str(i) for i in v]
        return []
    except Exception:
        return []

# =========================
# 3) 清洗：规范化字符串
# =========================
def normalize_text(s: str) -> str:
    if s is None:
        return ""
    s = str(s)

    # 统一括号
    s = s.replace("（", "(").replace("）", ")")

    # 统一破折号/连字符
    s = s.replace("—", "-").replace("–", "-").replace("－", "-")

    # 清理多余空白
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

def clean_keyword(k: str) -> str:
    """清洗 matched_keywords 里的单个关键词，使其更稳定。"""
    k = normalize_text(k)
    if not k:
        return ""
    # 去除开头编号/符号（如果你关键词里也混进了序号）
    k = re.sub(r"^[\(]?\s*\d+\s*[\)]\s*", "", k)
    k = re.sub(r"^\d+\)\s*", "", k)
    # 去掉两侧引号类噪声
    k = k.strip(" '\"")
    return k.strip()

# =========================
# 4) 读取数据
# =========================
df = pd.read_csv(INPUT_CSV, encoding="utf-8-sig")

for col in [COL_VIDEO_ID, COL_LEVEL2]:
    if col not in df.columns:
        raise KeyError(f"CSV缺少列：{col}。当前列：{list(df.columns)}")

if COL_KEYWORDS not in df.columns:
    raise KeyError(f"CSV缺少列：{COL_KEYWORDS}（代表性物象字段）。当前列：{list(df.columns)}")

unique_videos = df[COL_VIDEO_ID].nunique(dropna=True)
total_frames = len(df)

# 解析列表字段
df["level2_list_raw"] = df[COL_LEVEL2].apply(parse_list_cell)
df["kw_list_raw"] = df[COL_KEYWORDS].apply(parse_list_cell)

# =========================
# 5) 展平：帧 -> 二级符号（并拆分一级/二级）
# =========================
exp_sym = df[[COL_VIDEO_ID, "level2_list_raw"]].explode("level2_list_raw")
exp_sym = exp_sym.dropna(subset=["level2_list_raw"])
exp_sym["raw_label"] = exp_sym["level2_list_raw"].astype(str).str.strip()
exp_sym = exp_sym[exp_sym["raw_label"] != ""]

tmp = exp_sym["raw_label"].apply(lambda x: pd.Series(split_level1_level2(x), index=["level1", "level2"]))
exp_sym = pd.concat([exp_sym[[COL_VIDEO_ID, "raw_label"]], tmp], axis=1)
exp_sym = exp_sym[exp_sym["level2"].astype(str).str.strip() != ""]

# =========================
# 6) 2.3-1：总体二级符号TopN + 占比 + 集中度
# =========================
overall_l2_freq = (
    exp_sym["level2"].value_counts()
    .rename_axis("二级视觉符号")
    .reset_index(name="出现次数")
)
total_l2_occ = int(overall_l2_freq["出现次数"].sum()) if len(overall_l2_freq) else 0
overall_l2_freq["占比"] = overall_l2_freq["出现次数"] / total_l2_occ if total_l2_occ else 0.0
topN_overall = overall_l2_freq.head(TOP_N_OVERALL).copy()

def cum_share(n):
    if len(overall_l2_freq) >= n:
        return float(overall_l2_freq.head(n)["占比"].sum())
    return 0.0

concentration_df = pd.DataFrame({
    "区间": ["Top1", "Top3", "Top5", "Top10", "Top20"],
    "累计占比": [cum_share(1), cum_share(3), cum_share(5), cum_share(10), cum_share(20)]
})
concentration_df["格式化值"] = concentration_df["累计占比"].apply(lambda x: f"{x:.2%}")

# =========================
# 7) 2.3-3：一级类下TopK二级符号
# =========================
exp_l1_ok = exp_sym[exp_sym["level1"].astype(str).str.strip() != ""].copy()
l1_l2_freq = (
    exp_l1_ok.groupby(["level1", "level2"])
    .size()
    .rename("出现次数")
    .reset_index()
)
l1_tot = l1_l2_freq.groupby("level1")["出现次数"].sum().rename("一级类总次数").reset_index()
l1_l2_freq = l1_l2_freq.merge(l1_tot, on="level1", how="left")
l1_l2_freq["类内占比"] = l1_l2_freq["出现次数"] / l1_l2_freq["一级类总次数"]

l1_topK = (
    l1_l2_freq.sort_values(["level1", "出现次数"], ascending=[True, False])
    .groupby("level1", as_index=False, group_keys=False)
    .head(TOP_K_PER_L1)
    .reset_index(drop=True)
)

# =========================
# 8) 2.3-4：二级符号覆盖视频数/覆盖率（推荐）
# =========================
video_l2_pairs = exp_sym[[COL_VIDEO_ID, "level2"]].drop_duplicates()
l2_video_cov = (
    video_l2_pairs["level2"].value_counts()
    .rename_axis("二级视觉符号")
    .reset_index(name="覆盖视频数")
)
l2_video_cov["视频覆盖率"] = l2_video_cov["覆盖视频数"] / unique_videos if unique_videos else 0.0
overall_l2_with_cov = overall_l2_freq.merge(l2_video_cov, on="二级视觉符号", how="left")

# =========================
# 9) 新增：代表性物象（matched_keywords）统计
# 思路：在帧级把 keywords 展开，然后与“该帧有哪些二级符号”做关联
# 这里采用“同帧共现”作为代表性物象的来源（符合你当前数据结构）
# =========================

# (a) 帧 -> keywords 展开
cols_for_kw = [COL_VIDEO_ID, "kw_list_raw"]
if COL_FRAME_PATH in df.columns:
    cols_for_kw.append(COL_FRAME_PATH)

exp_kw = df[cols_for_kw].explode("kw_list_raw")
exp_kw = exp_kw.dropna(subset=["kw_list_raw"])
exp_kw["keyword"] = exp_kw["kw_list_raw"].apply(clean_keyword)
exp_kw = exp_kw[exp_kw["keyword"] != ""]

# (b) 帧 -> symbols（带 frame_path 以便更精准关联）
cols_for_sym = [COL_VIDEO_ID, "level2_list_raw"]
if COL_FRAME_PATH in df.columns:
    cols_for_sym.append(COL_FRAME_PATH)

exp_frame_sym = df[cols_for_sym].explode("level2_list_raw")
exp_frame_sym = exp_frame_sym.dropna(subset=["level2_list_raw"])
exp_frame_sym["raw_label"] = exp_frame_sym["level2_list_raw"].astype(str).str.strip()
exp_frame_sym = exp_frame_sym[exp_frame_sym["raw_label"] != ""]

tmp2 = exp_frame_sym["raw_label"].apply(lambda x: pd.Series(split_level1_level2(x), index=["level1", "level2"]))
exp_frame_sym = pd.concat([exp_frame_sym[[COL_VIDEO_ID] + ([COL_FRAME_PATH] if COL_FRAME_PATH in df.columns else [])], tmp2], axis=1)
exp_frame_sym = exp_frame_sym[exp_frame_sym["level2"].astype(str).str.strip() != ""]

# (c) 同帧关联：把某帧的 keyword 关联到该帧出现的每个二级符号
join_keys = [COL_VIDEO_ID]
if COL_FRAME_PATH in df.columns:
    join_keys.append(COL_FRAME_PATH)

sym_kw = exp_frame_sym.merge(exp_kw[join_keys + ["keyword"]], on=join_keys, how="inner")

# (d) 统计：每个二级符号下，关键词出现次数（occurrence）
l2_kw_occ = (
    sym_kw.groupby(["level2", "keyword"])
    .size()
    .rename("关键词出现次数")
    .reset_index()
)

# 取每个二级符号 TopN 关键词
l2_kw_top = (
    l2_kw_occ.sort_values(["level2", "关键词出现次数"], ascending=[True, False])
    .groupby("level2", as_index=False, group_keys=False)
    .head(TOP_KW_PER_L2)
    .reset_index(drop=True)
)

# (e) 更稳健的口径：关键词覆盖帧数（同一帧出现多次只计1）
if COL_FRAME_PATH in df.columns:
    l2_kw_frame_cov = (
        sym_kw.drop_duplicates(subset=["level2", "keyword", COL_VIDEO_ID, COL_FRAME_PATH])
        .groupby(["level2", "keyword"])
        .size()
        .rename("覆盖帧数")
        .reset_index()
    )
else:
    # 没有 frame_path 的情况下，只能按 video_id 粗略去重
    l2_kw_frame_cov = (
        sym_kw.drop_duplicates(subset=["level2", "keyword", COL_VIDEO_ID])
        .groupby(["level2", "keyword"])
        .size()
        .rename("覆盖视频数(替代覆盖帧数)")
        .reset_index()
    )

# 合并两个口径（更方便你挑“代表性符号”）
l2_kw_merged = l2_kw_top.merge(l2_kw_frame_cov, on=["level2", "keyword"], how="left")

# (f) 再做一张：按（一级类, 二级符号）输出代表性物象（更贴合2.3.2写作）
sym_kw_l1 = sym_kw.copy()
sym_kw_l1 = sym_kw_l1[sym_kw_l1["level1"].astype(str).str.strip() != ""]

l1_l2_kw_occ = (
    sym_kw_l1.groupby(["level1", "level2", "keyword"])
    .size()
    .rename("关键词出现次数")
    .reset_index()
)

l1_l2_kw_top = (
    l1_l2_kw_occ.sort_values(["level1", "level2", "关键词出现次数"], ascending=[True, True, False])
    .groupby(["level1", "level2"], as_index=False, group_keys=False)
    .head(TOP_KW_PER_L1_L2)
    .reset_index(drop=True)
)

# =========================
# 10) 附：清洗映射样例（核验）
# =========================
mapping_sample = (
    exp_sym[["raw_label", "level1", "level2"]]
    .drop_duplicates()
    .head(100)
    .reset_index(drop=True)
)

# =========================
# 11) 输出Excel
# =========================
out = Path(OUTPUT_XLSX)
out.parent.mkdir(parents=True, exist_ok=True)

with pd.ExcelWriter(out, engine="openpyxl") as writer:
    topN_overall.to_excel(writer, sheet_name=f"2.3-1_二级符号Top{TOP_N_OVERALL}", index=False)
    concentration_df.to_excel(writer, sheet_name="2.3-2_集中度摘要", index=False)
    l1_topK.to_excel(writer, sheet_name=f"2.3-3_一级类下Top{TOP_K_PER_L1}", index=False)
    overall_l2_with_cov.to_excel(writer, sheet_name="2.3-4_二级符号频次+覆盖", index=False)

    # 新增：代表性物象
    l2_kw_merged.to_excel(writer, sheet_name=f"2.3-5_二级符号_物象Top{TOP_KW_PER_L2}", index=False)
    l1_l2_kw_top.to_excel(writer, sheet_name=f"2.3-6_一级二级_物象Top{TOP_KW_PER_L1_L2}", index=False)

    mapping_sample.to_excel(writer, sheet_name="附_清洗映射样例", index=False)

print("✅ 2.3 升级统计完成！输出：", out)
print("视频总数：", unique_videos, " | 总帧数：", total_frames)
print("二级符号总出现次数：", total_l2_occ)
print("Top10累计占比（集中度）：", f"{cum_share(10):.2%}")
print("代表性物象关联记录数（sym_kw行数）：", len(sym_kw))
