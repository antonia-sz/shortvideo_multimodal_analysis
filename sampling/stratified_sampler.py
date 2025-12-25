"""
===========================================================
  stratified_sampling.py
  ---------------------------------------------------------
  功能：分层随机抽样工具

  主要功能：
  1. 从母体数据中按多个分层变量进行分层随机抽样
  2. 支持自定义抽样比例（默认20%）
  3. 自动调整各层抽样数量，确保总样本量精确
  4. 固定随机种子保证结果可复现
  5. 输出分层统计报告和抽样结果

  配置项：
  - INPUT_FILE: 输入数据 Excel 文件路径
  - OUTPUT_FILE: 输出抽样结果 Excel 文件路径
  - COL_QUARTER/COL_LIKETIER: 分层变量列名
  - SAMPLE_RATIO: 抽样比例
  - RANDOM_SEED: 随机种子

  输出：Excel 文件，包含抽样后的数据
===========================================================
"""

import pandas as pd
import numpy as np
import os

# =====================（一）脚本配置区：你只要改这里 =====================

# 输入总表路径（即 1763 条母体）
INPUT_FILE = r"文件路径" 

# 输出样本表路径
OUTPUT_FILE = r"文件路径"


# 分层所依赖的两个字段（这些列你已经在 Excel 中算好）
COL_QUARTER = "发布季度"        # 例如：2024Q4、2025Q1、2025Q2…
COL_LIKETIER = "点赞档位"   # 例如：10w-20w、20w-50w、50w-100w、100w+

# 抽样比例（论文设定为 20%）
SAMPLE_RATIO = 0.20

# 固定随机种子（保证抽样结果可复现，非常重要）
RANDOM_SEED = 42

# ========================================================================


def adjust_sample_counts(strata_df: pd.DataFrame, target: int) -> pd.DataFrame:
    """
    --------------------------------------------------------------
    【功能说明】
    - 初步按比例计算每层应抽样数量后，各层四舍五入
      会导致“加总 != 目标样本量 target”。
    - 这个函数用于自动微调，使总样本量严格等于 target。

    【策略】
    - 如果总数少了：优先在“母体数量多的层”里 +1
    - 如果总数多了：优先在“大层”里 -1（同时保证 n>=1）
    --------------------------------------------------------------
    """
    current_total = strata_df["n_sample"].sum()

    # 情况 1：已经等于目标，不需调整
    if current_total == target:
        return strata_df

    diff = target - current_total  # 正数 = 需要增加；负数 = 需要减少

    # ---- 情况 2：需要增加样本 ----
    if diff > 0:
        # 按母体大小从大到小排序（大层优先调）
        strata_df = strata_df.sort_values("N", ascending=False).reset_index(drop=True)
        idx = 0
        while diff > 0 and idx < len(strata_df):
            strata_df.loc[idx, "n_sample"] += 1
            diff -= 1
            idx = (idx + 1) % len(strata_df)

    # ---- 情况 3：需要减少样本 ----
    elif diff < 0:
        diff = -diff
        strata_df = strata_df.sort_values("N", ascending=False).reset_index(drop=True)
        idx = 0
        while diff > 0 and idx < len(strata_df):
            # 为避免某层被抽到 0，至少保留 1 条
            if strata_df.loc[idx, "n_sample"] > 1:
                strata_df.loc[idx, "n_sample"] -= 1
                diff -= 1
            idx = (idx + 1) % len(strata_df)

    return strata_df


def main():
    print("\n=====================================================")
    print(">> 1. 读取母体总表：", INPUT_FILE)
    print("=====================================================")

    # 读取 Excel（默认 sheet1）
    df = pd.read_excel(INPUT_FILE, sheet_name=0)

    # 删除“季度”或“点赞档位”为空的行（通常不会为空）
    df_valid = df.dropna(subset=[COL_QUARTER, COL_LIKETIER]).copy()
    total_N = len(df_valid)
    print(f">> 有效母体样本量：{total_N} 条\n")

    # ======================================================
    print("=====================================================")
    print(">> 2. 分层统计母体数量（季度 × 点赞档位）")
    print("=====================================================")

    # 按分层变量进行 groupby
    strata = (
        df_valid
        .groupby([COL_QUARTER, COL_LIKETIER])
        .size()
        .reset_index(name="N")
        .sort_values([COL_QUARTER, COL_LIKETIER])
    )

    print(strata, "\n")

    # ======================================================
    print("=====================================================")
    print(">> 3. 计算每层应抽样数量（抽样比例 = 20%）")
    print("=====================================================")

    target_sample_size = int(round(total_N * SAMPLE_RATIO))
    sample_ratio = target_sample_size / total_N

    print(f">> 总母体：{total_N} 条")
    print(f">> 抽样比例：{SAMPLE_RATIO:.2%}")
    print(f">> 目标样本量 ≈ {target_sample_size} 条\n")

    # 初步计算抽样数量（四舍五入）
    strata["n_sample_raw"] = strata["N"] * sample_ratio
    strata["n_sample"] = strata["n_sample_raw"].round().astype(int)

    # 保底：每层至少抽 1 条（适合论文逻辑）
    strata.loc[(strata["N"] > 0) & (strata["n_sample"] == 0), "n_sample"] = 1

    # 调整总和，使之等于 target_sample_size
    strata = adjust_sample_counts(strata, target_sample_size)

    print(">> 调整后的各层抽样数量：\n")
    print(strata[[COL_QUARTER, COL_LIKETIER, "N", "n_sample"]])
    print("\n>> 抽样数量总和：", strata["n_sample"].sum(), "\n")

    # ======================================================
    print("=====================================================")
    print(">> 4. 每层内随机抽样（random_seed 固定 = 可复现）")
    print("=====================================================")

    np.random.seed(RANDOM_SEED)

    # 构造一个字典 {(季度, 点赞档位): 要抽样的数量}
    strata_dict = {
        (row[COL_QUARTER], row[COL_LIKETIER]): int(row["n_sample"])
        for _, row in strata.iterrows()
    }

    # groupby + apply 逐层抽样
    def sample_group(group):
        key = (group.iloc[0][COL_QUARTER], group.iloc[0][COL_LIKETIER])
        n = strata_dict.get(key, 0)

        if n <= 0:
            return group.iloc[0:0]  # 返回空

        # 如果母体数量本来就 <= n，则全取（小样本策略）
        if len(group) <= n:
            return group

        return group.sample(n=n, random_state=RANDOM_SEED)

    sampled_df = (
        df_valid
        .groupby([COL_QUARTER, COL_LIKETIER], group_keys=False)
        .apply(sample_group)
        .reset_index(drop=True)
    )

    print("\n>> 实际抽出的样本量：", len(sampled_df))

    # 再打印一遍结果分层分布，便于写进论文
    check_strata = (
        sampled_df
        .groupby([COL_QUARTER, COL_LIKETIER])
        .size()
        .reset_index(name="实际抽样数")
        .sort_values([COL_QUARTER, COL_LIKETIER])
    )

    print("\n>> 抽样结果分层分布：\n")
    print(check_strata)

    # ======================================================
    print("=====================================================")
    print(">> 5. 输出最终样本 Excel")
    print("=====================================================")

    os.makedirs(os.path.dirname(OUTPUT_FILE), exist_ok=True)
    sampled_df.to_excel(OUTPUT_FILE, index=False)

    print(f"\n>> 已成功输出样本表：{OUTPUT_FILE}")
    print(">>（可用于：抓评论 / 视频下载 / 切帧 / 多模态分析）")
    print("=====================================================\n")


if __name__ == "__main__":
    main()
