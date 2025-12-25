# -*- coding: utf-8 -*-
"""
脚本名称：lda_topic_analysis.py
功能说明：基于 LDA 的短视频文本主题分析工具

主要功能：
1. 读取 Excel 数据，提取文本列进行分析
2. 文本预处理：清洗、jieba分词、停用词过滤
3. 在指定 K 范围内训练 LDA 模型
4. 计算 Topic Coherence，自动选择最优主题数
5. 导出主题关键词、文档主题分布、pyLDAvis可视化

配置项：
- INPUT_FILE: 输入 Excel 文件
- STOPWORDS_FILE: 停用词表文件
- K_MIN/K_MAX: 主题数搜索范围
- TEXT_COL: 文本列名

输出：
- lda_topics_keywords.csv: 各主题Top关键词
- output_with_topics.xlsx: 带主题分布的数据
- lda_vis_bestK.html: pyLDAvis可视化
- coherence_k4_10.png: Coherence曲线图
"""

import os
import re
import jieba
import pandas as pd
import matplotlib.pyplot as plt

from gensim import corpora, models
from gensim.models import CoherenceModel
import pyLDAvis
import pyLDAvis.gensim_models as gensimvis

# ==========================
# 1. 配置区（统一放在这里）
# ==========================

# 以脚本所在目录为基准，避免路径问题
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 全量数据表 & 停用词表（请根据实际情况修改文件名）
INPUT_FILE      = os.path.join(BASE_DIR, "input_data.xlsx")
STOPWORDS_FILE  = os.path.join(BASE_DIR, "stopwords.txt")

# 文本列名
TEXT_COL        = "作品描述"

# LDA 参数
K_MIN           = 4         # 主题数下界
K_MAX           = 10        # 主题数上界（包含）
TOP_N_WORDS     = 15        # 每个主题展示的关键词数
MIN_TEXT_LEN    = 4         # 清洗后文本最小长度
RANDOM_STATE    = 42        # 随机种子



# ==========================
# 2. 停用词加载
# ==========================

def load_stopwords(stopwords_path):
    """
    从给定文件加载停用词，一行一个。
    """
    stopwords = set()
    if not os.path.exists(stopwords_path):
        print(f"警告：未找到停用词文件 {stopwords_path}，将只使用极少量内置停用词。")
        return {"的", "了", "和", "是", "啊", "呢", "吧"}

    print(f"从文件加载停用词：{stopwords_path}")
    with open(stopwords_path, "r", encoding="utf-8") as f:
        for line in f:
            w = line.strip()
            if w:
                stopwords.add(w)

    # 可以额外补充一些抖音场景特有停用词
    domain_extra = {
        "哈哈", "哈哈哈", "哈哈哈哈", "视频", "作品",
        "关注", "点赞", "转发", "评论", "收藏",
        "真的", "感觉", "觉得", "可以", "有点",
        "一下", "一下子", "一下儿"
    }
    stopwords |= domain_extra
    return stopwords


stopwords = load_stopwords(STOPWORDS_FILE)


# ==========================
# 3. 文本清洗
# ==========================

def clean_text(text: str) -> str:
    """
    文本清洗：
    1）统一为字符串
    2）去掉 nan
    3）去除 URL
    4）去除 #话题标签
    5）去除非常规符号，仅保留中文、英文、数字和空白
    """
    if not isinstance(text, str):
        text = str(text)
    text = text.strip()

    if text.lower() == "nan":
        return ""

    # 去 URL
    text = re.sub(r"https?://\S+", " ", text)

    # 去 #话题标签
    text = re.sub(r"#\S+", " ", text)

    # 只保留中文、英文、数字和空白
    text = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9\s]", " ", text)

    # 合并多余空格
    text = re.sub(r"\s+", " ", text).strip()

    return text


# ==========================
# 4. 文本预处理（清洗 + 分词）
# ==========================

def preprocess_texts(df, text_col, min_len=4):
    raw_texts = df[text_col].astype(str).fillna("")
    cleaned_texts = []
    valid_indices = []

    print("\n[步骤1] 文本清洗与长度过滤...")
    for idx, t in raw_texts.items():
        ct = clean_text(t)
        if len(ct) >= min_len:
            cleaned_texts.append(ct)
            valid_indices.append(idx)

    print(f"总样本数：{len(raw_texts)}")
    print(f"清洗后长度 ≥ {min_len} 的样本数：{len(cleaned_texts)}")

    print("\n[步骤2] jieba 分词 + 停用词过滤...")
    texts_tokens = []
    for ct in cleaned_texts:
        tokens = jieba.lcut(ct)
        tokens = [w for w in tokens if w not in stopwords and len(w) > 1]
        texts_tokens.append(tokens)

    # 再过滤一遍空文档
    final_texts_tokens = []
    final_indices = []
    for toks, idx in zip(texts_tokens, valid_indices):
        if toks:
            final_texts_tokens.append(toks)
            final_indices.append(idx)

    print(f"最终参与 LDA 的文本数：{len(final_texts_tokens)}")
    return final_texts_tokens, final_indices


# ==========================
# 5. 构建词典与语料
# ==========================

def build_corpus(texts_tokens):
    print("\n[步骤3] 构建词典与语料...")
    dictionary = corpora.Dictionary(texts_tokens)

    # 过滤极端词：出现次数 <5 或 出现比例 >50% 的词
    dictionary.filter_extremes(no_below=5, no_above=0.5)

    corpus = [dictionary.doc2bow(text) for text in texts_tokens]
    print(f"词典大小（过滤极端词后）：{len(dictionary)}")
    return dictionary, corpus


# ==========================
# 6. 训练不同 K 的 LDA 并计算 Coherence
# ==========================

def train_lda_and_compute_coherence(dictionary, corpus, texts_tokens,
                                    k_min=4, k_max=10, random_state=42):
    models_dict = {}
    coherence_values = {}

    print("\n[步骤4] 在不同 K 下训练 LDA 并计算 Coherence...")
    for k in range(k_min, k_max + 1):
        print(f"\n  训练 LDA，K = {k} ...")
        lda_model = models.LdaModel(
            corpus=corpus,
            id2word=dictionary,
            num_topics=k,
            random_state=random_state,
            chunksize=200,
            passes=10,
            alpha='auto',
            eta='auto'
        )
        models_dict[k] = lda_model

        coherence_model = CoherenceModel(
            model=lda_model,
            texts=texts_tokens,
            dictionary=dictionary,
            coherence='c_v'
        )
        coherence = coherence_model.get_coherence()
        coherence_values[k] = coherence
        print(f"  K = {k}, Coherence(c_v) = {coherence:.4f}")

    return models_dict, coherence_values


def plot_coherence(coherence_values, output_path="coherence_k4_10.png"):
    print("\n[步骤5] 绘制 Coherence 曲线...")
    ks = sorted(coherence_values.keys())
    cvs = [coherence_values[k] for k in ks]

    plt.figure(figsize=(8, 5))
    plt.plot(ks, cvs, marker='o')
    plt.xlabel("Number of Topics (K)")
    plt.ylabel("Coherence (c_v)")
    plt.title("LDA Topic Coherence vs K")
    plt.xticks(ks)
    plt.grid(True)
    plt.tight_layout()
    plt.savefig(output_path, dpi=300)
    plt.close()
    print(f"Coherence 曲线已保存为：{output_path}")


# ==========================
# 7. 导出主题关键词 & 文档主题分布
# ==========================

def export_topic_keywords(lda_model, output_csv="lda_topics_keywords.csv",
                          top_n=15):
    print("\n[步骤6] 导出各主题 Top 关键词...")
    topics_data = []
    for topic_id in range(lda_model.num_topics):
        terms = lda_model.show_topic(topic_id, topn=top_n)
        for rank, (word, weight) in enumerate(terms, start=1):
            topics_data.append({
                "topic_id": topic_id,
                "rank": rank,
                "word": word,
                "weight": weight
            })

    df_topics = pd.DataFrame(topics_data)
    df_topics.to_csv(output_csv, index=False, encoding="utf-8-sig")
    print(f"主题关键词已保存为：{output_csv}")


def add_doc_topics_to_df(df, lda_model, dictionary, corpus,
                         valid_indices,
                         output_excel="harbin_1763_with_topics.xlsx"):
    print("\n[步骤7] 将文档-主题分布回写到 Excel...")

    num_topics = lda_model.num_topics

    # 初始化列
    for t_id in range(num_topics):
        df[f"topic_{t_id}"] = None
    df["main_topic"] = None
    df["main_topic_prob"] = None

    for row_idx, bow in zip(valid_indices, corpus):
        doc_topics = lda_model.get_document_topics(bow, minimum_probability=0.0)
        topic_probs = [0.0] * num_topics
        for t_id, prob in doc_topics:
            topic_probs[t_id] = prob

        for t_id in range(num_topics):
            df.at[row_idx, f"topic_{t_id}"] = topic_probs[t_id]

        main_t = max(range(num_topics), key=lambda i: topic_probs[i])
        df.at[row_idx, "main_topic"] = main_t
        df.at[row_idx, "main_topic_prob"] = topic_probs[main_t]

    df.to_excel(output_excel, index=False)
    print(f"带主题分布的新 Excel 已保存为：{output_excel}")


# ==========================
# 8. pyLDAvis 可视化
# ==========================

def save_lda_vis_html(lda_model, corpus, dictionary,
                      output_html="lda_vis_bestK.html"):
    print("\n[步骤8] 生成 pyLDAvis 主题可视化...")
    vis_data = gensimvis.prepare(lda_model, corpus, dictionary)
    pyLDAvis.save_html(vis_data, output_html)
    print(f"pyLDAvis 可视化已保存为：{output_html}")


# ==========================
# 9. 主流程
# ==========================

def main():
    print(f"读取 Excel 文件：{INPUT_FILE}")
    df = pd.read_excel(INPUT_FILE)

    # 文本预处理
    texts_tokens, valid_indices = preprocess_texts(
        df,
        text_col=TEXT_COL,
        min_len=MIN_TEXT_LEN
    )

    # 构建词典与语料
    dictionary, corpus = build_corpus(texts_tokens)

    # 训练不同 K 的 LDA 并计算 Coherence
    models_dict, coherence_values = train_lda_and_compute_coherence(
        dictionary,
        corpus,
        texts_tokens,
        k_min=K_MIN,
        k_max=K_MAX,
        random_state=RANDOM_STATE
    )

    # 绘制 Coherence 曲线
    plot_coherence(coherence_values, output_path=os.path.join(BASE_DIR, "coherence_k4_10.png"))

    # 选择 Coherence 最高的 K
    best_k = max(coherence_values, key=coherence_values.get)
    print(f"\n>>> Coherence 最高的 K 为：{best_k}，将以此训练最终模型。")

    lda_best = models_dict[best_k]

    # 导出主题关键词
    export_topic_keywords(
        lda_best,
        output_csv=os.path.join(BASE_DIR, "lda_topics_keywords.csv"),
        top_n=TOP_N_WORDS
    )

    # 文档-主题分布回写 Excel
    add_doc_topics_to_df(
        df,
        lda_best,
        dictionary,
        corpus,
        valid_indices,
        output_excel=os.path.join(BASE_DIR, "output_with_topics.xlsx")
    )

    # 生成 pyLDAvis 可视化
    save_lda_vis_html(
        lda_best,
        corpus,
        dictionary,
        output_html=os.path.join(BASE_DIR, "lda_vis_bestK.html")
    )

    print("\n全部流程完成 ✅")
    print("你现在可以：")
    print("1）查看 coherence_k4_10.png → 解释如何选择 K")
    print("2）打开 lda_topics_keywords.csv → 给各主题命名")
    print("3）在 output_with_topics.xlsx 中做后续统计和可视化")
    print("4）用浏览器打开 lda_vis_bestK.html → 看主题间距离 & 词分布")


if __name__ == "__main__":
    main()
