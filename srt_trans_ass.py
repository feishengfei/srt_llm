#!/usr/bin/env python3
import argparse
import asyncio
import aiohttp
import pysrt
from tqdm import tqdm

# ===================== 【用户可修改常量区】 =====================
# 手动维护本地模型列表，index0 = 默认首选模型
MODEL_KEYS = [
    "deepseek-v4-pro-qwen3.5-9b-uncensored-mlx",
    "deepseek-v4-pro-qwen3.5-9b-uncensored-heretic",
    "openai-gpt-oss-20b-heretic-uncensored-neo-imatrix",
    "gemma-4-e4b-it",
    "openai/gpt-oss-20b"
]

LM_STUDIO_HOST = "localhost"
LM_STUDIO_PORT = 1234
API_NATIVE_BASE = f"http://{LM_STUDIO_HOST}:{LM_STUDIO_PORT}/api/v1"
API_COMPAT_BASE = f"http://{LM_STUDIO_HOST}:{LM_STUDIO_PORT}/v1"

# ASS Script Info
ASS_PLAYRES_X = 1920
ASS_PLAYRES_Y = 1080

# ASS样式：源字幕(中文主字幕)
STYLE_SOURCE = dict(
    Name="Source",
    Fontname="PingFang SC",
    Fontsize=26,
    PrimaryColour="&H00FFFFFF",
    OutlineColour="&H00000000",
    BackColour="&H00000000",
    Bold=1,
    Italic=0,
    Underline=0,
    StrikeOut=0,
    ScaleX=100,
    ScaleY=100,
    Spacing=0,
    Angle=0,
    BorderStyle=1,
    Outline=1,
    Shadow=0.5,
    Alignment=2,
    MarginL=20,
    MarginR=20,
    MarginV=70,
    Encoding=1
)

# ASS样式：翻译目标字幕（副字幕，在下方，字号小，灰色）
STYLE_TARGET = dict(
    Name="Target",
    Fontname="PingFang SC",
    Fontsize=16,
    PrimaryColour="&H00CCCCCC",
    OutlineColour="&H00000000",
    BackColour="&H00000000",
    Bold=0,
    Italic=0,
    Underline=0,
    StrikeOut=0,
    ScaleX=100,
    ScaleY=100,
    Spacing=0,
    Angle=0,
    BorderStyle=1,
    Outline=1,
    Shadow=0.5,
    Alignment=2,
    MarginL=20,
    MarginR=20,
    MarginV=120,
    Encoding=1
)

# 语种对应的system prompt
LANG_PROMPTS = {
    "en": "You are a professional subtitle translator, translate Chinese into English. Output ONLY translation result, no explanation, no extra notes, no markdown.",
    "ja": "あなたはプロの字幕翻訳者です。中国語を日本語に翻訳してください。翻訳結果だけ出力し、説明・コメント・Markdownを一切含めないでください。",
    "ko": "당신은 전문 자막 번역가입니다. 중국어를 한국어로 번역하세요. 번역 결과만 출력하고 설명, 주석, 마크다운을 절대 넣지 마세요."
}

MAX_RETRY = 3
REQUEST_TIMEOUT = 30
SLIDING_WINDOW_SIZE = 2  # 取前面N条原始中文作为参考上下文
# =================================================================

def build_ass_style_line(style: dict) -> str:
    fmt = "Style: {Name},{Fontname},{Fontsize},{PrimaryColour},{SecondaryColour},{BackColour},{Bold},{Italic},{Underline},{StrikeOut},{ScaleX},{ScaleY},{Spacing},{Angle},{BorderStyle},{Outline},{Shadow},{Alignment},{MarginL},{MarginR},{MarginV},{Encoding}"
    style["SecondaryColour"] = "&H00000000"
    return fmt.format(**style)


def srt_time_to_ass(t: pysrt.SubRipTime) -> str:
    """SRT HH:MM:SS,mmm → ASS H:MM:SS.cc"""
    total_seconds = t.hours * 3600 + t.minutes * 60 + t.seconds
    centi = t.milliseconds // 10
    return f"{t.hours}:{t.minutes:02d}:{t.seconds:02d}.{centi:02d}"


def build_ass_content(srt_items: list[pysrt.SubRipItem], translated_list: list[str]) -> str:
    ass_lines = []
    ass_lines.append("[Script Info]")
    ass_lines.append(f"ScriptType: v4.00+")
    ass_lines.append(f"PlayResX: {ASS_PLAYRES_X}")
    ass_lines.append(f"PlayResY: {ASS_PLAYRES_Y}")
    ass_lines.append("")
    ass_lines.append("[V4+ Styles]")
    ass_lines.append("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding")
    ass_lines.append(build_ass_style_line(STYLE_SOURCE))
    ass_lines.append(build_ass_style_line(STYLE_TARGET))
    ass_lines.append("")
    ass_lines.append("[Events]")
    ass_lines.append("Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text")

    for sub, target_text in zip(srt_items, translated_list):
        start = srt_time_to_ass(sub.start)
        end = srt_time_to_ass(sub.end)
        src_text = sub.text.replace("\n", "\\N")
        tgt_text = target_text.replace("\n", "\\N") if target_text else ""
        ass_lines.append(f"Dialogue: 0,{start},{end},Source,,0,0,0,,{src_text}")
        ass_lines.append(f"Dialogue: 0,{start},{end},Target,,0,0,0,,{tgt_text}")
    return "\n".join(ass_lines)


async def check_lmstudio_connect(session: aiohttp.ClientSession):
    url = f"{API_NATIVE_BASE}/models"
    try:
        async with session.get(url, timeout=5) as resp:
            if resp.status != 200:
                raise RuntimeError(f"LM Studio connect fail status={resp.status}")
    except Exception as e:
        raise SystemExit(f"❌ 无法连接 LM Studio {LM_STUDIO_HOST}:{LM_STUDIO_PORT} , error: {e}")


async def get_loaded_model_list(session: aiohttp.ClientSession):
    url = f"{API_NATIVE_BASE}/models"
    async with session.get(url, timeout=10) as resp:
        resp.raise_for_status()
        data = await resp.json()
    return data["models"]


async def load_model(session: aiohttp.ClientSession, model_key: str):
    print(f"🔄 正在加载模型: {model_key}")
    url = f"{API_NATIVE_BASE}/models/load"
    payload = {"model": model_key}
    async with session.post(url, json=payload, timeout=120) as resp:
        if resp.status >=400:
            text = await resp.text()
            raise RuntimeError(f"加载模型失败 status={resp.status}, resp={text}")
        print(f"✅ 模型 {model_key} 加载完成")


async def unload_all_models(session: aiohttp.ClientSession):
    print("\n🧹 执行卸载全部模型，释放内存")
    url = f"{API_NATIVE_BASE}/models/unload"
    try:
        async with session.post(url, timeout=60) as resp:
            if resp.status !=200:
                print(f"⚠️ 卸载模型返回非200: {resp.status}")
    except Exception as e:
        print(f"⚠️ 卸载模型异常 {e}")


async def translate_one(
    session: aiohttp.ClientSession,
    sem: asyncio.Semaphore,
    system_prompt: str,
    ref_texts: list[str],
    current_text: str,
    model_identifier: str
) -> str:
    user_parts = []
    for idx, rt in enumerate(ref_texts):
        user_parts.append(f"【参考上文{idx+1}】：{rt}")
    user_parts.append("\n只翻译下面片段，不要翻译参考内容，只输出译文，不要任何解释、注释：")
    user_parts.append("---待翻译片段---")
    user_parts.append(current_text)
    user_content = "\n".join(user_parts)

    payload = {
        "model": model_identifier,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content}
        ]
    }
    url = f"{API_COMPAT_BASE}/chat/completions"

    for attempt in range(MAX_RETRY):
        async with sem:
            try:
                async with session.post(url, json=payload, timeout=REQUEST_TIMEOUT) as resp:
                    resp.raise_for_status()
                    j = await resp.json()
                    res_text = j["choices"][0]["message"]["content"].strip()
                    return res_text
            except Exception as e:
                await asyncio.sleep(1.0 * (attempt+1))
                if attempt == MAX_RETRY - 1:
                    print(f"\n⚠️本条翻译多次失败: {str(e)}, 原文:{current_text[:60]}")
                    return ""
    return ""


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-i", "--input-srt", required=True, help="输入srt文件路径")
    parser.add_argument("-o", "--output-ass", required=True, help="输出ass文件路径")
    parser.add_argument("-l", "--lang", default="en", choices=["en","ja","ko"], help="目标语种 en/ja/ko 默认en")
    parser.add_argument("-G", "--jobs", type=int, default=1, help="并发请求数，默认1串行")
    parser.add_argument("-M", "--model-index", type=int, default=0, help="内置模型列表下标，默认0")
    args = parser.parse_args()

    # 校验model index
    if args.model_index <0 or args.model_index >= len(MODEL_KEYS):
        print(f"❌ model-index 越界。合法下标范围:0~{len(MODEL_KEYS)-1}")
        for i,k in enumerate(MODEL_KEYS):
            print(f"  [{i}] {k}")
        raise SystemExit(1)
    target_model_key = MODEL_KEYS[args.model_index]
    system_prompt = LANG_PROMPTS[args.lang]

    # 解析srt
    srt_subs = pysrt.open(args.input_srt)
    items = list(srt_subs)
    print(f"📖 读取SRT完成，共 {len(items)} 条字幕")

    connector = aiohttp.TCPConnector(limit=args.jobs+4)
    async with aiohttp.ClientSession(connector=connector) as session:
        await check_lmstudio_connect(session)
        all_models = await get_loaded_model_list(session)
        all_keys = {m["key"] for m in all_models}
        if target_model_key not in all_keys:
            raise SystemExit(f"❌脚本内置模型key {target_model_key} 在LM‑Studio返回模型列表不存在，请核对MODEL_KEYS")

        # 判断是否已经加载实例
        model_meta = next(m for m in all_models if m["key"] == target_model_key)
        loaded_instances = model_meta.get("loaded_instances", [])
        if len(loaded_instances) == 0:
            await load_model(session, target_model_key)
        else:
            print(f"✅ 模型 {target_model_key} 已经处于加载状态，复用")

        semaphore = asyncio.Semaphore(args.jobs)
        tasks = []
        ref_buffer = []
        # 注意：即使并发，滑动参考上下文按原始顺序的源文本；任务列表按顺序构建
        for idx, sub in enumerate(items):
            current_raw = sub.text.strip()
            ref = ref_buffer[-SLIDING_WINDOW_SIZE:]
            task = translate_one(
                session=session,
                sem=semaphore,
                system_prompt=system_prompt,
                ref_texts=ref,
                current_text=current_raw,
                model_identifier=target_model_key
            )
            tasks.append(task)
            ref_buffer.append(current_raw)

        translated_results = []
        pbar = tqdm(total=len(tasks), desc="翻译进度")
        for coro in asyncio.as_completed(tasks):
            res = await coro
            translated_results.append(res)
            pbar.update(1)
        pbar.close()

        # as_completed会乱序，恢复原始顺序
        # 重新执行 gather 保证顺序（简单方案）
        translated_results = await asyncio.gather(*tasks)

        ass_text = build_ass_content(items, translated_results)
        with open(args.output_ass, "w", encoding="utf‑8") as f:
            f.write(ass_text)
        print(f"\n✅ ASS输出完成 → {args.output_ass}")

        await unload_all_models(session)


if __name__ == "__main__":
    asyncio.run(main())
