"""
脚本名称：frame_sampler.py
功能说明：视频帧分层抽样工具

主要功能：
1. 从帧图片目录中随机抽取部分视频
2. 对每个被抽中的视频，再随机抽取若干帧
3. 将抽样结果保存为文本文件，供后续处理使用

用途：
- 为开放式视觉编码准备抽样数据
- 用于测试或验证视觉符号分类体系的完整性

配置项：
- frames_root: 帧图片根目录
- sample_videos: 抽取的视频数量（默认30个）
- frames_per_video: 每个视频抽取的帧数（默认5帧）

输出：文本文件，每行一个抽样帧的路径
"""

import os
import random

# =========================
# 配置区（请根据实际情况修改）
# =========================
frames_root = "./frames"      # 帧图片根目录
num_sample_videos = 30        # 抽取的视频数量
frames_per_video = 5          # 每个视频抽取的帧数
output_file = "sample_frames.txt"  # 输出文件名

# =========================
# 主逻辑
# =========================
output_list = []

# 1. 随机选取指定数量的视频
video_ids = [d for d in os.listdir(frames_root) if os.path.isdir(os.path.join(frames_root, d))]
sample_videos = random.sample(video_ids, k=min(num_sample_videos, len(video_ids)))

for vid in sample_videos:
    vdir = os.path.join(frames_root, vid)
    all_frames = sorted([f for f in os.listdir(vdir) if f.lower().endswith((".jpg", ".png"))])
    if not all_frames:
        continue
    
    # 2. 每个视频抽取指定数量的帧
    n = min(frames_per_video, len(all_frames))
    sampled = random.sample(all_frames, k=n)
    
    for fname in sampled:
        output_list.append(os.path.join(vdir, fname))

# 保存抽样结果
with open(output_file, "w", encoding="utf-8") as f:
    for path in output_list:
        f.write(path + "\n")

print(f"共抽取 {len(output_list)} 张帧用于开放式符号提取。")
