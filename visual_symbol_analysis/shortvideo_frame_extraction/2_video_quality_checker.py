"""
脚本名称：check_videos_and_match_excel.py
功能说明：已下载视频质检工具

主要功能：
1. 扫描 videos 目录下所有已下载的 mp4 视频文件
2. 检测文件大小是否低于阈值（默认 200KB），识别可能下载失败或损坏的视频
3. 通过 video_id 将异常视频文件映射回 Excel 中的原始分享链接
4. 输出异常视频清单并保存为 Excel 文件，便于后续重新下载

配置项：
- EXCEL_PATH: 原始 Excel 文件路径（用于反查链接）
- SAVE_DIR: 视频保存目录
- OUTPUT_BAD_EXCEL: 异常视频清单输出文件名
- SIZE_THRESHOLD: 判定异常视频的文件大小阈值（字节）

输出：异常视频列表保存为 bad_videos.xlsx，包含文件名、视频ID、文件大小、原始链接
"""

import os
import re
import hashlib
import pandas as pd

# =========================
# 1. 配置区（按需修改）
# =========================

EXCEL_PATH = "input_data.xlsx"   # 你的 Excel 文件（请修改为实际文件名）
SAVE_DIR = "videos"                       # 视频保存目录
OUTPUT_BAD_EXCEL = "bad_videos.xlsx"      # 异常视频输出表

# 判定“异常视频”的大小阈值（字节）
# 之前下载脚本里用的是 50_000，这里可以适当调高一点，比如 200KB
SIZE_THRESHOLD = 200_000   # 200KB，按需调整

# =========================
# 2. 工具函数：与下载脚本保持一致
# =========================

def get_video_id(url: str) -> str:
    """
    从原始链接里提取 video_id，如果没有就用 md5 生成一个。
    必须与下载脚本中的 get_video_id 保持一致！
    """
    m = re.search(r'/video/(\d+)', url)
    if m:
        return m.group(1)
    return hashlib.md5(url.encode("utf-8")).hexdigest()[:12]


# =========================
# 3. 读取 Excel，建立 video_id → 链接 的映射
# =========================

def build_id_to_url_mapping():
    df = pd.read_excel(EXCEL_PATH)

    # 自动找“链接”这一列
    link_col = None
    for col in df.columns:
        if "链接" in col or "url" in col.lower():
            link_col = col
            break

    if not link_col:
        raise ValueError("未在 Excel 中找到包含链接的列，请检查列名。")

    id_to_url = {}
    rows = []

    for idx, row in df.iterrows():
        link = row.get(link_col)
        if not isinstance(link, str) or not link.strip():
            continue
        vid = get_video_id(link)
        # 只保留第一条映射即可
        if vid not in id_to_url:
            id_to_url[vid] = link

    return id_to_url


# =========================
# 4. 扫描 videos 文件夹，找出异常文件
# =========================

def scan_videos_and_match():
    if not os.path.isdir(SAVE_DIR):
        raise FileNotFoundError(f"视频目录不存在：{SAVE_DIR}")

    id_to_url = build_id_to_url_mapping()

    bad_records = []

    for fname in os.listdir(SAVE_DIR):
        if not fname.lower().endswith(".mp4"):
            continue

        fpath = os.path.join(SAVE_DIR, fname)
        size = os.path.getsize(fpath)

        # 文件名去掉扩展名就是 video_id
        video_id = os.path.splitext(fname)[0]

        if size < SIZE_THRESHOLD:
            link = id_to_url.get(video_id, None)
            bad_records.append({
                "file_name": fname,
                "video_id": video_id,
                "file_size_bytes": size,
                "file_size_kb": round(size / 1024, 2),
                "excel_link": link
            })

    return bad_records


# =========================
# 5. 主流程
# =========================

def main():
    bad_records = scan_videos_and_match()

    print("====== 视频质检结果 ======")
    print(f"判定异常阈值：{SIZE_THRESHOLD} 字节 (~{SIZE_THRESHOLD/1024:.1f} KB)")
    print(f"异常视频数量：{len(bad_records)}")

    if not bad_records:
        print("✅ 未发现异常视频文件，一切正常。")
        return

    # 打印所有异常视频的基本信息
    for rec in bad_records:
        print("-" * 80)
        print(f"文件名：{rec['file_name']}")
        print(f"视频ID：{rec['video_id']}")
        print(f"大小：{rec['file_size_bytes']} 字节 (~{rec['file_size_kb']} KB)")
        print(f"Excel原始链接：{rec['excel_link']}")

    # 保存为 Excel 方便后续处理
    df_bad = pd.DataFrame(bad_records)
    df_bad.to_excel(OUTPUT_BAD_EXCEL, index=False)
    print("\n已将异常视频列表保存为：", OUTPUT_BAD_EXCEL)


if __name__ == "__main__":
    main()
