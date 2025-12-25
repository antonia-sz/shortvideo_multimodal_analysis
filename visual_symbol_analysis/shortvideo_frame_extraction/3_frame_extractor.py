"""
脚本名称：frame_extract_all.py
功能说明：视频批量切帧工具（全量版）

主要功能：
1. 遍历指定目录下的所有视频文件（支持 mp4、mov、mkv 格式）
2. 使用 ffmpeg 对每个视频按 1fps（每秒1帧）进行抽帧
3. 每个视频的帧图片保存在以视频ID命名的独立子文件夹中
4. 显示处理进度和总耗时

配置项：
- ffmpeg_path: ffmpeg 可执行文件的绝对路径
- input_dir: 输入视频目录（存放待切帧的视频）
- output_dir: 输出帧图片目录

输出：每个视频的帧图片保存在 frames/{视频ID}/ 目录下，命名格式为 {视频ID}_0001.jpg
"""

import os
import subprocess
import time

# ========================
# 0. ffmpeg 的绝对路径（请修改为你的实际路径）
# ========================
ffmpeg_path = r"path/to/ffmpeg.exe"

# ========================
# 1. 路径配置（请修改为你的实际路径）
# ========================
input_dir = r"./videos"
output_dir = r"./frames"

os.makedirs(output_dir, exist_ok=True)

# ========================
# 2. 获取所有视频文件
# ========================
video_files = [f for f in os.listdir(input_dir) if f.lower().endswith((".mp4", ".mov", ".mkv"))]

print(f"本次将处理 {len(video_files)} 条视频…")

start_time = time.time()

# ========================
# 3. 逐条处理视频
# ========================
for idx, file in enumerate(video_files, start=1):
    video_path = os.path.join(input_dir, file)
    video_id = os.path.splitext(file)[0]
    video_out_dir = os.path.join(output_dir, video_id)

    os.makedirs(video_out_dir, exist_ok=True)

    cmd = [
        ffmpeg_path,
        "-i", video_path,
        "-vf", "fps=1",
        os.path.join(video_out_dir, f"{video_id}_%04d.jpg")
    ]

    print(f"[{idx}/{len(video_files)}] 正在处理：{video_id}")
    subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

elapsed = time.time() - start_time
print(f"🎉 全部切帧完成！耗时 {elapsed/60:.2f} 分钟")
