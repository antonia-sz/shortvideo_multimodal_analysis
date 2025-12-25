# -*- coding: utf-8 -*-
"""
脚本名称：sentiment_analysis.py
功能说明：基于 SnowNLP 的短视频文本情感分析工具

主要功能：
1. 读取包含文本和主题分类的 Excel 数据
2. 使用 SnowNLP 计算每条文本的情感得分（0-1）
3. 根据得分划分情感标签（正向/中性/负向）
4. 统计整体情感分布和按主题分组的情感分布
5. 输出详细的统计结果到 Excel

配置项：
- INPUT_FILE: 输入 Excel 文件（需包含 main_topic 列）
- OUTPUT_FILE: 输出 Excel 文件

输出：Excel 文件，包含情感得分、标签及分主题统计
"""

import re
import pandas as pd
from snownlp import SnowNLP
import matplotlib.pyplot as plt

# ========= 配置区（请根据实际情况修改文件名）=========
INPUT_FILE = "input_with_topics.xlsx"
OUTPUT_FILE = "output_with_sentiment.xlsx"

# 保证脚本和 Excel 在同一文件夹即可
# 然后在终端运行：python SnowNLP_sentiment_analysis.py


# ========= 工具函数 =========
def clean_text(text):
    """对作品描述做简单清洗：去掉链接、话题#号、首尾空格"""
    if pd.isna(text):
        return ""
    text = str(text)
    # 去掉 url
    text = re.sub(r"http[s]?://\S+", " ", text)
    # 去掉 #（保留话题词本身）
    text = text.replace("#", " ")
    # 合并多余空格
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def get_sentiment_score(text):
    """调用 SnowNLP 获取情感得分（0-1），越接近1越正向"""
    text = text.strip()
    if not text:
        return None
    s = SnowNLP(text)
    return s.sentiments


def label_sentiment(score):
    """根据得分打标签：正向 / 中性 / 负向"""
    if pd.isna(score):
        return "未知"
    if score > 0.66:
        return "正向"
    elif score < 0.33:
        return "负向"
    else:
        return "中性"


# ========= 主流程 =========
def main():
    print(">> 正在读取数据文件：", INPUT_FILE)
    df = pd.read_excel(INPUT_FILE)

    # 1. 文本清洗
    print(">> 对作品描述进行清洗...")
    df["作品描述_clean"] = df["作品描述"].apply(clean_text)

    # 2. 计算情感得分
    print(">> 计算情感得分（SnowNLP）...")
    df["sentiment_score"] = df["作品描述_clean"].apply(get_sentiment_score)

    # 3. 打情感标签
    df["sentiment_label"] = df["sentiment_score"].apply(label_sentiment)

    # 4. 处理主题字段
    # main_topic 原本是浮点数（0.0~4.0），这里转成 Int，方便分组
    if "main_topic" in df.columns:
        df["main_topic_int"] = df["main_topic"].astype("Int64")
    else:
        raise ValueError("找不到 main_topic 列，请检查 Excel 文件。")

    # 可选：给每个主题起一个更好懂的名字（你可以按自己的命名修改）
    topic_name_map = {
        0: "主题0：冰雪景观与冬季体验",
        1: "主题1：城市地标与欧陆空间",
        2: "主题2：地方美食与味觉体验",
        3: "主题3：人物叙事与情绪体验",
        4: "主题4：节庆活动与公共文化",
    }
    df["main_topic_name"] = df["main_topic_int"].map(topic_name_map)

    # ========= 结果 1：整体情感基调 =========
    overall_mean = df["sentiment_score"].mean()
    label_counts = df["sentiment_label"].value_counts(dropna=False)
    label_ratio = df["sentiment_label"].value_counts(normalize=True, dropna=False)

    print("\n====== 整体情感基调 ======")
    print(f"样本量：{len(df)} 条")
    print(f"情感得分均值：{overall_mean:.4f}（越接近 1 越正向）\n")

    print("情感标签计数：")
    print(label_counts, "\n")

    print("情感标签占比：")
    print((label_ratio * 100).round(2).astype(str) + "%")

    # ========= 结果 2：按主题的情感基调 =========
    topic_stats = (
        df.groupby("main_topic_name")["sentiment_score"]
        .agg(["count", "mean", "std"])
        .sort_values("mean", ascending=False)
    )

    topic_label_dist = (
        df.pivot_table(
            index="main_topic_name",
            columns="sentiment_label",
            values="序号",
            aggfunc="count",
            fill_value=0,
        )
        .sort_index()
    )

    print("\n====== 按主题的情感均值 ======")
    print(topic_stats)

    print("\n====== 按主题 × 情感标签 的分布 ======")
    print(topic_label_dist)

    # ========= 保存到 Excel =========
    print("\n>> 正在导出结果到 Excel：", OUTPUT_FILE)
    with pd.ExcelWriter(OUTPUT_FILE, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="data_with_sentiment")
        topic_stats.to_excel(writer, sheet_name="topic_sentiment_stats")
        topic_label_dist.to_excel(writer, sheet_name="topic_label_dist")

    print("[OK] 完成！你可以在 Excel 中查看详细结果。")

    # ========= 可选：画一个整体情感分布图（柱状） =========
    try:
        plt.figure()
        label_counts.plot(kind="bar")
        plt.title("整体情感标签分布")
        plt.xlabel("情感标签")
        plt.ylabel("样本数")
        plt.tight_layout()
        plt.show()
    except Exception as e:
        print("（绘图失败，可忽略）", e)


if __name__ == "__main__":
    main()
