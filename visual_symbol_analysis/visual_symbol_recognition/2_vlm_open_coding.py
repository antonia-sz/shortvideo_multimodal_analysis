"""
脚本名称：vlm_open_coding.py
功能说明：基于视觉语言模型(VLM)的开放式图像符号编码工具

主要功能：
1. 读取抽样帧图片列表文件
2. 调用 Qwen-VL 系列多模态大模型，对图片进行“开放式视觉编码”
3. 识别图片中与城市形象相关的视觉符号（地标、建筑、活动、食物等）
4. 输出结构化的 JSON 结果，包含符号名称、类别和描述

用途：
- 用于辅助构建/优化视觉符号分类体系
- 探索性地发现图像中的视觉元素，不依赖预设分类

配置项：
- SAMPLE_LIST: 抽样帧列表文件路径
- OUT_FILE: 输出结果文件路径
- API 密钥: 通过环境变量配置

输出：JSONL 格式文件，每行包含一张图片的编码结果
"""

import os
import base64
import json
from openai import OpenAI

# =========================
# 配置区（请根据实际情况修改）
# =========================

# 输入：抽样帧列表文件
SAMPLE_LIST = "sample_frames.txt"
# 输出：开放编码的 JSONL 文件
OUT_FILE = "open_coding_results.jsonl"

# API 配置（使用阿里云 DashScope 服务）
BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"

# 初始化客户端（API密钥请通过环境变量 DASHSCOPE_API_KEY 配置）
client = OpenAI(
    api_key=os.getenv("DASHSCOPE_API_KEY"),
    base_url=BASE_URL,
)

# ----------- Base64 编码函数 -----------
def encode_image(image_path):
    """将本地图像转换为 Base64 字符串"""
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")

# ----------- 增强版 Prompt（已优化）-----------
PROMPT = """
你是一名“城市旅游研究的视觉符号分析助手”，任务是对图片执行“开放式视觉编码”，重点识别与城市形象相关的视觉符号。

请基于画面内容进行观察，不依赖任何预设分类体系，但须优先关注能够代表城市特征、城市氛围、地域文化、活动场景的元素。

【非常重要的要求】

1. 优先识别下列与“城市形象”相关的视觉元素：
   - 城市地标、建筑风格、公共空间、街道景观
   - 冰雪、气候、自然环境等地域性特征
   - 城市活动、节庆、旅游行为、消费者行为
   - 城市生活方式、服务设施（如交通、商业、文旅设施）
   - 食物、小吃相关具有地域文化象征的元素
   - 标识类信息（城市名称、地点提示、温度显示、宣传语等）

2. 对于与城市形象无关的细碎元素（如个人手表、衣服印花、无意义的室内装潢细节等），请弱化或忽略，除非它们具有符号学意义（如集体服饰、仪式服装、民族特色服饰）。

3. 对每个视觉元素输出以下字段：
   - name：2〜6 字的简短名称（如“冰雪雾气”“欧式立柱”“户外泡池”“国旗悬挂”）
   - category：自然、建筑、人物、活动、食物、服务设施、环境特征、标识等
   - description：描述元素的视觉特征、位置，并说明其与场景或城市意象的关联

4. 输出必须是一个 JSON 数组，不要包含额外解释性文字。

5. 若画面内容不具有城市特征，请尽可能识别其中可能暗示“地域性”“文化性”或“活动性”的要素。

"""

# ----------- 图像描述函数 -----------
def describe_image(image_path):
    """调用 Qwen3-VL-Plus 对图片执行开放式符号编码"""
    
    # 自动判断图片类型（jpg/png/webp）
    ext = image_path.lower().split(".")[-1]
    if ext in ["jpg", "jpeg"]:
        mime = "jpeg"
    elif ext == "png":
        mime = "png"
    else:
        mime = "jpeg"  # 默认 jpeg
    
    img_b64 = encode_image(image_path)

    completion = client.chat.completions.create(
        model="qwen3-vl-plus",
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/{mime};base64,{img_b64}"
                        },
                    },
                    {
                        "type": "text",
                        "text": PROMPT,
                    },
                ],
            }
        ],
        temperature=0.2,
    )

    raw = completion.choices[0].message.content

    # 若模型输出不是 JSON，尽量尝试解析
    try:
        parsed = json.loads(raw)
    except Exception:
        parsed = raw  # 保存原始内容以供人工审阅

    return {
        "image_path": image_path,
        "elements": parsed,
    }

# ----------- 主程序 -----------
def main():
    if not os.path.exists(SAMPLE_LIST):
        print(f"找不到抽样列表文件：{SAMPLE_LIST}")
        return
    
    with open(SAMPLE_LIST, "r", encoding="utf-8") as f:
        image_paths = [line.strip() for line in f if line.strip()]

    with open(OUT_FILE, "w", encoding="utf-8") as f_out:
        for idx, img in enumerate(image_paths, 1):
            print(f"[{idx}/{len(image_paths)}] 处理：{img}")
            try:
                result = describe_image(img)
                f_out.write(json.dumps(result, ensure_ascii=False) + "\n")
            except Exception as e:
                print(f"处理 {img} 时出错：{e}")

    print("\n🎉 完成！开放编码结果已保存至：", OUT_FILE)


if __name__ == "__main__":
    main()
