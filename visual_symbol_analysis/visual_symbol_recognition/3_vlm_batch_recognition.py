"""
脚本名称：vlm_batch_recognition.py
功能说明：基于视觉语言模型(VLM)的视频帧视觉符号批量识别工具

主要功能：
1. 遍历指定目录下的所有视频帧图片
2. 调用 Qwen-VL 系列多模态大模型，根据预定义的符号体系进行多标签分类
3. 支持多线程并发处理，大幅提升处理速度
4. 支持断点续跑，中断后可从上次位置继续
5. 内置重试机制和优雅退出处理

配置项：
- FRAMES_ROOT: 帧图片根目录
- SYMBOL_JSON: 视觉符号体系 JSON 文件
- OUT_CSV: 输出结果 CSV 文件
- MAX_WORKERS: 并发线程数
- API 密钥: 通过环境变量配置

输出：CSV 文件，包含每张帧的视频ID、帧路径、识别到的符号类别和关键词
"""

import os
import json
import base64
import time
import traceback
import threading
import signal
import sys
from typing import List, Dict, Set
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd
from openai import OpenAI

# =========================
# 配置区：按需修改
# =========================

# 1. 关键帧根目录（请修改为你的实际路径）
FRAMES_ROOT = r"./frames"

# 2. 符号体系 JSON 文件（你之前生成的）
SYMBOL_JSON = os.path.join(os.path.dirname(__file__), "symbol_dict.json")

# 3. 输出结果 CSV（全量）
OUT_CSV = "visual_frame_raw_full.csv"

# 4. 每处理多少张帧就写盘一次（避免中途中断）
FLUSH_EVERY = 100

# 5. 并发配置
MAX_WORKERS = 8  # 并发线程数，建议从5开始，观察无429后可调高到10
MAX_RETRIES = 3  # 单个请求最大重试次数
RETRY_DELAY = 2  # 重试间隔（秒）

# 6. Qwen-VL API 配置（使用阿里云 DashScope 服务，API密钥请通过环境变量配置）
client = OpenAI(
    api_key=os.getenv("DASHSCOPE_API_KEY"),
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
)

MODEL_NAME = "qwen3-vl-plus"

# 线程锁，用于保护共享资源
write_lock = threading.Lock()
processed_lock = threading.Lock()

# 全局缓冲区引用，用于中断时保存
_global_buffer = None
_global_out_csv = None

def graceful_shutdown(signum, frame):
    """优雅退出：中断时保存缓冲区数据"""
    global _global_buffer, _global_out_csv
    print("\n⚠️ 检测到中断信号，正在保存缓冲区数据...")
    if _global_buffer and _global_out_csv:
        flush_to_csv(_global_buffer, _global_out_csv)
        print(f"💾 已保存 {len(_global_buffer)} 条缓冲数据到 {_global_out_csv}")
    print("👋 程序已安全退出")
    sys.exit(0)

# 注册信号处理
signal.signal(signal.SIGINT, graceful_shutdown)  # Ctrl+C

# =========================
# 工具函数
# =========================

def encode_image_to_base64(image_path: str) -> str:
    """将本地图片编码为 base64 字符串"""
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def load_symbol_dict(path: str) -> List[Dict]:
    """加载视觉符号体系 JSON"""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def build_class_list_text(symbol_dict: List[Dict]) -> str:
    """把符号体系渲染成文本，注入到 prompt 中"""
    lines = []
    for i, item in enumerate(symbol_dict, start=1):
        level1 = item.get("level1", "")
        level2 = item.get("level2", "")
        keywords = item.get("keywords", [])
        kw_str = "、".join(keywords)
        lines.append(f"{i}）{level1} - {level2}\n代表性符号（示例）：{kw_str}\n")
    return "\n".join(lines)


def build_prompt(symbol_dict: List[Dict]) -> str:
    """使用你优化后的版本，构造最终 prompt 文本"""
    class_list_text = build_class_list_text(symbol_dict)

    prompt = f"""
你是一名"城市旅游视觉符号"标注员，需要根据我提供的符号体系，对输入图片进行多标签标注。

请严格遵守以下规则：

1. 只能从我提供的【二级符号类别】中选择标签，不允许自己创造新的类别。
2. 一张图片可以对应多个二级符号类别，也可以一个都没有。
3. 判定一个类别是否出现时，请以该类别下的"代表性符号（示例）"为依据。
4. 输出结果必须使用 JSON 格式，只包含两个字段：
   - "level2_symbols"
   - "matched_keywords"
5. 不要输出任何解释性文字或额外字段。
6. 如果画面中的元素与代表性符号接近（例如形状、颜色、功能类似），也请视作出现。
7. 如果你不确定是否匹配，请选择最接近的 1–2 个符号类别，并在 matched_keywords 中写出你判断的依据。

下面是本研究使用的“城市旅游视觉符号体系”：

【符号体系】：
{class_list_text}

请只输出一个 JSON 对象，格式如下：
{{
  "level2_symbols": [...],
  "matched_keywords": [...]
}}
"""
    return prompt.strip()


def infer_image_mime(path: str) -> str:
    """根据文件后缀推断图片 MIME 类型"""
    ext = os.path.splitext(path)[1].lower()
    if ext in [".jpg", ".jpeg"]:
        return "image/jpeg"
    elif ext == ".webp":
        return "image/webp"
    else:
        return "image/png"


def call_qwen_for_image_with_retry(base64_image: str, user_prompt: str, image_mime: str = "image/png") -> Dict:
    """
    调用 Qwen-VL-Plus，带重试机制。
    返回结构：
    {
      "level2_symbols": [...],
      "matched_keywords": [...],
      "error": None or "错误信息"
    }
    """
    image_url = f"data:{image_mime};base64,{base64_image}"
    
    last_error = None
    for attempt in range(MAX_RETRIES):
        try:
            completion = client.chat.completions.create(
                model=MODEL_NAME,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image_url",
                                "image_url": {"url": image_url},
                            },
                            {
                                "type": "text",
                                "text": user_prompt,
                            },
                        ],
                    }
                ],
            )

            content = completion.choices[0].message.content

            # 兼容 string / list 两种返回形式
            if isinstance(content, str):
                text = content
            elif isinstance(content, list):
                parts = []
                for c in content:
                    if isinstance(c, dict) and c.get("type") == "text":
                        parts.append(c.get("text", ""))
                text = "".join(parts)
            else:
                text = str(content)

            text = text.strip()

            # 尝试解析 JSON
            try:
                data = json.loads(text)
                level2 = data.get("level2_symbols", [])
                keywords = data.get("matched_keywords", [])
                if not isinstance(level2, list):
                    level2 = []
                if not isinstance(keywords, list):
                    keywords = []
                return {
                    "level2_symbols": level2,
                    "matched_keywords": keywords,
                    "error": None,
                }
            except Exception:
                # JSON 解析失败，但请求成功，不重试
                return {
                    "level2_symbols": [],
                    "matched_keywords": [],
                    "error": f"JSON解析失败: {text[:100]}",
                }
                
        except Exception as e:
            last_error = str(e)
            # 检查是否是限流错误
            if "429" in last_error or "rate" in last_error.lower():
                wait_time = RETRY_DELAY * (attempt + 1)  # 指数退避
                print(f"⚠️ 触发限流，等待 {wait_time} 秒后重试...")
                time.sleep(wait_time)
            else:
                time.sleep(RETRY_DELAY)
    
    # 所有重试都失败
    return {
        "level2_symbols": [],
        "matched_keywords": [],
        "error": f"重试{MAX_RETRIES}次后失败: {last_error}",
    }


def scan_all_frames(root: str) -> List[Dict]:
    """遍历 FRAMES_ROOT 下所有图片，返回列表：{video_id, frame_path}"""
    frames = []
    for dirpath, dirnames, filenames in os.walk(root):
        for fname in filenames:
            if not fname.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                continue
            frame_path = os.path.join(dirpath, fname)
            video_id = os.path.basename(os.path.dirname(frame_path))
            frames.append({"video_id": video_id, "frame_path": frame_path})
    return frames


def load_processed_frames(out_csv: str) -> Set[str]:
    """如果 CSV 已存在，读出已处理过的 frame_path，用于断点续跑"""
    if not os.path.exists(out_csv):
        return set()
    try:
        df = pd.read_csv(out_csv)
        if "frame_path" in df.columns:
            return set(df["frame_path"].astype(str).tolist())
        return set()
    except Exception:
        return set()


def process_single_frame(item: Dict, prompt_text: str) -> Dict:
    """处理单张帧，返回结果行"""
    frame_path = item["frame_path"]
    video_id = item["video_id"]
    
    try:
        base64_img = encode_image_to_base64(frame_path)
        mime = infer_image_mime(frame_path)
        result = call_qwen_for_image_with_retry(base64_img, prompt_text, image_mime=mime)
        
        return {
            "video_id": video_id,
            "frame_path": frame_path,
            "level2_symbols": json.dumps(result["level2_symbols"], ensure_ascii=False),
            "matched_keywords": json.dumps(result["matched_keywords"], ensure_ascii=False),
            "error": result.get("error"),
        }
    except Exception as e:
        return {
            "video_id": video_id,
            "frame_path": frame_path,
            "level2_symbols": json.dumps([], ensure_ascii=False),
            "matched_keywords": json.dumps([], ensure_ascii=False),
            "error": str(e),
        }


def flush_to_csv(rows: List[Dict], out_csv: str):
    """线程安全地写入 CSV"""
    if not rows:
        return
    
    # 移除 error 列（不写入 CSV）
    rows_clean = [{k: v for k, v in row.items() if k != "error"} for row in rows]
    
    with write_lock:
        df = pd.DataFrame(rows_clean)
        if os.path.exists(out_csv):
            df.to_csv(out_csv, mode="a", header=False, index=False, encoding="utf-8-sig")
        else:
            df.to_csv(out_csv, index=False, encoding="utf-8-sig")


# =========================
# 主流程
# =========================

def main():
    print("📌 加载符号体系 JSON...")
    symbol_dict = load_symbol_dict(SYMBOL_JSON)
    prompt_text = build_prompt(symbol_dict)

    print("📌 扫描全部帧图片...")
    all_frames = scan_all_frames(FRAMES_ROOT)
    print(f"📌 共发现图片帧：{len(all_frames)} 张")

    if not all_frames:
        print("❌ 未发现任何图片，请检查 FRAMES_ROOT 路径是否正确。")
        return

    # 断点续跑：读出已处理过的 frame_path
    processed = load_processed_frames(OUT_CSV)
    if processed:
        print(f"📌 检测到已有结果文件：{OUT_CSV}，已处理帧数量：{len(processed)}")
    else:
        print("📌 未检测到已有结果文件，将从头开始处理。")

    # 过滤出待处理的帧
    pending_frames = [item for item in all_frames if item["frame_path"] not in processed]
    print(f"📌 待处理帧数量：{len(pending_frames)}")
    
    if not pending_frames:
        print("✅ 所有帧已处理完成！")
        return

    print(f"📌 启动并发处理，线程数：{MAX_WORKERS}")
    
    global _global_buffer, _global_out_csv
    rows_buffer = []
    _global_buffer = rows_buffer  # 关联全局引用
    _global_out_csv = OUT_CSV
    total_done = 0
    total_errors = 0
    start_time = time.time()

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        # 提交所有任务
        future_to_item = {
            executor.submit(process_single_frame, item, prompt_text): item 
            for item in pending_frames
        }
        
        # 收集结果
        for future in as_completed(future_to_item):
            try:
                row = future.result()
                
                with processed_lock:
                    rows_buffer.append(row)
                    total_done += 1
                    
                    if row.get("error"):
                        total_errors += 1
                        print(f"⚠️ [{total_done}/{len(pending_frames)}] {row['frame_path']} → 错误: {row['error'][:50]}")
                    else:
                        symbols = json.loads(row["level2_symbols"])
                        print(f"✅ [{total_done}/{len(pending_frames)}] {os.path.basename(row['frame_path'])} → {symbols}")
                    
                    # 定期写盘
                    if len(rows_buffer) >= FLUSH_EVERY:
                        flush_to_csv(rows_buffer, OUT_CSV)
                        print(f"💾 已写入 {len(rows_buffer)} 条结果到 {OUT_CSV}")
                        rows_buffer = []
                        
            except Exception as e:
                print(f"❌ Future 异常: {e}")
                traceback.print_exc()

    # 写入剩余缓冲
    if rows_buffer:
        flush_to_csv(rows_buffer, OUT_CSV)
        print(f"💾 已写入剩余 {len(rows_buffer)} 条结果到 {OUT_CSV}")

    elapsed = time.time() - start_time
    print(f"\n🎉 全量处理完成！")
    print(f"   - 本次处理帧数：{total_done}")
    print(f"   - 错误数量：{total_errors}")
    print(f"   - 耗时：{elapsed:.1f} 秒")
    print(f"   - 平均速度：{total_done / elapsed:.2f} 帧/秒")
    print(f"   - 结果已保存到：{OUT_CSV}")


if __name__ == "__main__":
    main()