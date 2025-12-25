"""
脚本名称：level1_symbol_distribution.py
功能说明：一级视觉符号宏观分布统计工具

主要功能：
1. 统计一级符号类别的帧级出现频次和占比
2. 统计一级符号类别的视频覆盖率（至少出现一次的视频数）
3. 对原始标签进行清洗和规范化（去除编号、统一格式）
4. 输出清洗映射样例供核验

配置项：
- INPUT_CSV: 帧级识别结果 CSV 文件
- OUTPUT_XLSX: 输出 Excel 文件
- SEP_L1_L2: 一级/二级符号分隔符

输出：Excel 文件，包含帧级分布、视频覆盖率、清洗映射样例等Sheet
"""

import pandas as pd
import ast
import re
from pathlib import Path

# ========= 配置区（请根据实际情况修改）=========
INPUT_CSV = r"./input/frame_recognition_results.csv"           # 请修改为实际路径
OUTPUT_XLSX = r"./output/level1_symbol_distribution.xlsx"     # 请修改为实际路径

COL_VIDEO_ID = "video_id"
COL_LEVEL2 = "level2_symbols"
SEP_L1_L2 = " - "  # 一级/二级分隔符（你体系里就是这个）

# ========= 工具：解析 level2_symbols =========
def parse_list_cell(x):
    """把单元格解析为 Python list。"""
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

def extract_level1(label: str):
    """
    从二级标签中抽取一级类
    输入示例：'冰雪体验与北方风貌 - 冬季生活方式'
    """
    if label is None:
        return None
    s = str(label).strip()
    if not s:
        return None
    if SEP_L1_L2 in s:
        return s.split(SEP_L1_L2, 1)[0].strip()
    return None  # 没有分隔符则无法抽取一级类

def clean_level1(level1: str):
    """
    统一清洗一级类名称：
    - 去除前缀编号：26） / 26) / (26) / （26） 等
    - 去除多余空格
    """
    if level1 is None:
        return None
    s = str(level1).strip()
    if not s:
        return None

    # 1) 去掉开头的“可选括号 + 数字 + 右括号”，允许中英文括号、全角/半角
    #    匹配示例：26）xxx / 26) xxx / (26)xxx / （26） xxx
    s = re.sub(r"^[\(\（]?\s*\d+\s*[\)\）]\s*", "", s)

    # 2) 再做一次常规空白清理
    s = re.sub(r"\s+", " ", s).strip()

    return s

# ========= 读取 =========
df = pd.read_csv(INPUT_CSV, encoding="utf-8-sig")

# 基本校验
for col in [COL_VIDEO_ID, COL_LEVEL2]:
    if col not in df.columns:
        raise KeyError(f"CSV缺少列：{col}。当前列：{list(df.columns)}")

# 解析成列表并展开（帧 -> 多符号）
df["level2_list"] = df[COL_LEVEL2].apply(parse_list_cell)
exploded = df[[COL_VIDEO_ID, "level2_list"]].explode("level2_list")
exploded = exploded.dropna(subset=["level2_list"])
exploded["level2_list"] = exploded["level2_list"].astype(str).str.strip()
exploded = exploded[exploded["level2_list"] != ""]

# 提取一级类 + 清洗一级类
exploded["level1_raw"] = exploded["level2_list"].apply(extract_level1)
exploded["level1"] = exploded["level1_raw"].apply(clean_level1)

# 过滤无效一级类
exploded = exploded.dropna(subset=["level1"])
exploded = exploded[exploded["level1"].astype(str).str.strip() != ""]

# 视频总数（以CSV内 unique video_id 为准）
unique_videos = df[COL_VIDEO_ID].nunique(dropna=True)

# ========= 附：清洗映射样例（帮助你核验是否清洗到位） =========
# 只保留那些“清洗前后不同”的映射，抽样展示
mapping_df = (
    exploded[["level1_raw", "level1"]]
    .drop_duplicates()
)
mapping_changed = mapping_df[mapping_df["level1_raw"].fillna("") != mapping_df["level1"].fillna("")]
mapping_sample = mapping_changed.head(50).reset_index(drop=True)

# ========= 表2.2-A：一级类帧级分布（次数/占比） =========
# “帧级出现次数”这里按展开后的记录计数（一级类被识别到的总次数）
level1_frame_freq = (
    exploded["level1"].value_counts()
    .rename_axis("一级视觉符号类别")
    .reset_index(name="帧级出现次数")
)
total_occ = int(level1_frame_freq["帧级出现次数"].sum()) if len(level1_frame_freq) else 0
level1_frame_freq["帧级占比"] = level1_frame_freq["帧级出现次数"] / total_occ if total_occ else 0.0

# ========= 表2.2-B：一级类视频覆盖（覆盖视频数/覆盖率） =========
# 覆盖定义：某视频至少出现过一次该一级类
video_level1_pairs = exploded[[COL_VIDEO_ID, "level1"]].drop_duplicates()
level1_video_cov = (
    video_level1_pairs["level1"].value_counts()
    .rename_axis("一级视觉符号类别")
    .reset_index(name="覆盖视频数")
)
level1_video_cov["视频覆盖率"] = level1_video_cov["覆盖视频数"] / unique_videos if unique_videos else 0.0

# ========= 输出 Excel =========
out = Path(OUTPUT_XLSX)
out.parent.mkdir(parents=True, exist_ok=True)

with pd.ExcelWriter(out, engine="openpyxl") as writer:
    level1_frame_freq.to_excel(writer, sheet_name="表2.2-A_帧级分布", index=False)
    level1_video_cov.to_excel(writer, sheet_name="表2.2-B_视频覆盖", index=False)
    mapping_sample.to_excel(writer, sheet_name="附_清洗映射样例", index=False)

print("✅ 2.2 汇总（清洗版）完成：", out)
print("视频总数：", unique_videos)
print("一级类数量（清洗后）：", level1_frame_freq.shape[0])
print("清洗前后发生变化的映射条目数：", mapping_changed.shape[0])
