#!/usr/bin/env python3
import argparse
import requests
from tqdm import tqdm
from pathlib import Path
import time
import sys
# ===================== 【用户可修改常量区】 =====================
MODEL_KEYS = [
    "gemma-4-e4b-it",
    "openai/gpt-oss-20b",
]
LM_STUDIO_HOST = "localhost"
LM_STUDIO_PORT = 1234
API_NATIVE_BASE = f"http://{LM_STUDIO_HOST}:{LM_STUDIO_PORT}/api/v1"
API_COMPAT_BASE = f"http://{LM_STUDIO_HOST}:{LM_STUDIO_PORT}/v1"
# 重复文本合并翻译优化配置
MERGE_SAME_TEXT = True
MAX_MERGE_TEXT_LEN = 120   # 超过该字符数的字幕，禁止分组复用，强制独立翻译
# 临时日志固定路径
TEMP_DIR = Path("/tmp/")
LOG_FILENAME = "srt_trans_ass.log"
TEMP_LOG_PATH = TEMP_DIR / LOG_FILENAME
ASPECT_PRESETS = {
    "9:16": {
        "playres_x": 1080,
        "playres_y": 1920,
        "wrap_style": 1,
        "style_source": dict(
            Name="Source",
            Fontname="PingFang SC",
            Fontsize=76,
            PrimaryColour="&H00FFFFFF",
            SecondaryColour="&H00000000",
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
            Outline=2,
            Shadow=0.8,
            Alignment=2,
            MarginL=40,
            MarginR=40,
            MarginV=300,
            Encoding=1
        ),
        "style_target": dict(
            Name="Target",
            Fontname="PingFang SC",
            Fontsize=60,
            PrimaryColour="&H0000FFFF",
            SecondaryColour="&H00000000",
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
            Outline=2,
            Shadow=0.8,
            Alignment=8,
            MarginL=40,
            MarginR=40,
            MarginV=1600,
            Encoding=1
        )
    },
    "16:9": {
        "playres_x": 1920,
        "playres_y": 1080,
        "wrap_style": 1,
        "style_source": dict(
            Name="Source",
            Fontname="PingFang SC",
            Fontsize=56,
            PrimaryColour="&H00FFFFFF",
            SecondaryColour="&H00000000",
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
            Outline=2,
            Shadow=0.8,
            Alignment=2,
            MarginL=40,
            MarginR=40,
            MarginV=80,
            Encoding=1
        ),
        "style_target": dict(
            Name="Target",
            Fontname="PingFang SC",
            Fontsize=40,
            PrimaryColour="&H0000FFFF",
            SecondaryColour="&H00000000",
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
            Outline=2,
            Shadow=0.8,
            Alignment=8,
            MarginL=40,
            MarginR=40,
            MarginV=920,
            Encoding=1
        )
    }
}
LANG_PROMPTS = {
    "cn": """你是专业字幕翻译人员。将文本翻译成中文。
规则：
1. 仅输出最终译文。
2. 不得输出任何思考过程、分析、推理、解释内容。
3. 不使用Markdown格式，不加注释，不附带额外文字。
""",
    "en": """You are professional subtitle translator. Translate Chinese text to English.
RULES:
1. ONLY output final translated text.
2. DO NOT output any thinking process, analysis, reasoning, explanation.
3. No markdown, no notes, no extra words.
""",
    "ja": """あなたはプロの字幕翻訳者。日本語へ翻訳してください。
ルール：
1. 翻訳結果のテキストだけ出力せよ。
2. 思考プロセス、分析、解説を一切出力禁止。
3. Markdown、注釈、余分な文章は出力しない。
4. 振假名は「漢字 (かんじ)」の形式で出力する。
""",
    "ko": """전문 자막 번역가입니다. 중국어를 한국어로 번역하십시오.
규칙:
1. 최종 번역된 텍스트만 출력하십시오.
2. 사고과정, 분석, 설명 절대 출력 금지.
3. 마크다운, 주석, 불필요한 문장 금지."""
}

FURI_PROMPT = """あなたは日本語振假名付け専門。入力した日本語テキストに対し、必要な漢字のみ「漢字(かんじ)」形式で振仮名を付けて出力せよ。
ルール：
1. 振仮名付けしたテキストだけ出力。元テキストを改変しない。
2. 思考、解説、注釈、Markdown一切出力禁止。
3. 読みが明らかな常用漢字には振仮名を不要。難読・固有名詞のみ振仮名を付ける。
4. 入力の改行位置を維持する。"""

REASONING_MODE = "off" #  "off" | "low" | "medium" | "high" | "on"
MAX_RETRY = 3
REQUEST_TIMEOUT = 60
SLIDING_WINDOW_SIZE = 2
MAX_OUTPUT_TOKENS = 262144
TEMPERATURE = 0.1
# =================================================================
def build_ass_style_line(style: dict) -> str:
    fmt = "Style: {Name},{Fontname},{Fontsize},{PrimaryColour},{SecondaryColour},{BackColour},{Bold},{Italic},{Underline},{StrikeOut},{ScaleX},{ScaleY},{Spacing},{Angle},{BorderStyle},{Outline},{Shadow},{Alignment},{MarginL},{MarginR},{MarginV},{Encoding}"
    style["SecondaryColour"] = "&H00000000"
    return fmt.format(**style)

def srt_time_to_ass(hours, minutes, seconds, milliseconds) -> str:
    total_seconds = hours * 3600 + minutes * 60 + seconds
    centi = milliseconds // 10
    return f"{hours}:{minutes:02d}:{seconds:02d}.{centi:02d}"

def build_ass_content(srt_items: list,
                     translated_list: list[str],
                     source_text_list: list[str],
                     playres_x: int,
                     playres_y: int,
                     wrap_style: int,
                     style_source: dict,
                     style_target: dict) -> str:
    ass_lines = []
    ass_lines.append("[Script Info]")
    ass_lines.append(f"ScriptType: v4.00+")
    ass_lines.append(f"PlayResX: {playres_x}")
    ass_lines.append(f"PlayResY: {playres_y}")
    ass_lines.append(f"WrapStyle: {wrap_style}")
    ass_lines.append("")
    ass_lines.append("[V4+ Styles]")
    ass_lines.append("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding")
    ass_lines.append(build_ass_style_line(style_source))
    ass_lines.append(build_ass_style_line(style_target))
    ass_lines.append("")
    ass_lines.append("[Events]")
    ass_lines.append("Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text")
    for sub, target_text, src_text in zip(srt_items, translated_list, source_text_list):
        start = srt_time_to_ass(sub.start.hours, sub.start.minutes, sub.start.seconds, sub.start.milliseconds)
        end = srt_time_to_ass(sub.end.hours, sub.end.minutes, sub.end.seconds, sub.end.milliseconds)
        src_text_ass = src_text.replace("\n", "\\N")
        tgt_text = target_text.replace("\n", "\\N") if target_text else ""
        ass_lines.append(f"Dialogue: 0,{start},{end},Source,,0,0,0,,{src_text_ass}")
        ass_lines.append(f"Dialogue: 0,{start},{end},Target,,0,0,0,,{tgt_text}")
    return "\n".join(ass_lines)

def check_lmstudio_connect():
    url = f"{API_NATIVE_BASE}/models"
    try:
        resp = requests.get(url, timeout=5)
        if resp.status_code != 200:
            raise RuntimeError(f"LM Studio connect fail status={resp.status_code}")
    except Exception as e:
        raise SystemExit(f"❌ 无法连接 LM Studio {LM_STUDIO_HOST}:{LM_STUDIO_PORT} , error: {e}")

def get_loaded_model_list():
    url = f"{API_NATIVE_BASE}/models"
    resp = requests.get(url, timeout=10)
    resp.raise_for_status()
    data = resp.json()
    return data["models"]

def load_model(model_key: str):
    print(f"🔄 正在加载模型: {model_key}")
    url = f"{API_NATIVE_BASE}/models/load"
    payload = {"model": model_key}
    resp = requests.post(url, json=payload, timeout=120)
    if resp.status_code >= 400:
        text = resp.text
        raise RuntimeError(f"加载模型失败 status={resp.status_code}, resp={text}")
    print(f"✅ 模型 {model_key} 加载完成")

def unload_all_models(loaded_model_list):
    print(f"\n🧹 全部任务完成，执行卸载全部模型，释放内存")
    url = f"{API_NATIVE_BASE}/models/unload"
    for model_meta in loaded_model_list:
        instances = model_meta.get("loaded_instances", [])
        for inst_id in instances:
            _id = inst_id.get("id", "unknown")
            print(f'🧹 unloading:{_id}')
            payload = {"instance_id": _id}
            try:
                resp = requests.post(url, json=payload, timeout=60)
                if resp.status_code not in (200,201):
                    print(f"⚠️ 卸载实例 {inst_id} -> {_id} 返回状态码: {resp.status_code}, resp={resp.text}")
                else:
                    print(f"✅ 已卸载实例 instance_id={inst_id}, _id={_id}")
            except Exception as e:
                print(f"⚠️ 卸载实例 {inst_id} 异常 {e}")

def translate_one(system_prompt: str,
                  ref_texts: list[str],
                  current_text: str,
                  model_identifier: str,
                  log_fh):
    user_parts = []
    for idx, rt in enumerate(ref_texts):
        user_parts.append(f"【参考上文{idx+1}】：{rt}")
    user_parts.append("\n只翻译下面片段，不要翻译参考内容，只输出译文，不要任何解释、注释：")
    user_parts.append("---待翻译片段---")
    user_parts.append(current_text)
    user_content = "\n".join(user_parts)
    # ========== 使用新原生接口 /api/v1/chat ==========
    payload = {
        "model": model_identifier,
        "system_prompt": system_prompt,
        "input": user_content,
        "temperature": TEMPERATURE,
        "max_output_tokens": MAX_OUTPUT_TOKENS,
#        "reasoning": REASONING_MODE,
        "stream": False,
        "store": False
    }
    url = f"{API_NATIVE_BASE}/chat"
    for attempt in range(MAX_RETRY):
        try:
            resp = requests.post(url, json=payload, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
            j = resp.json()
            # 解析新接口返回 output 数组，提取 type=message 的内容
            res_text = ""
            for item in j.get("output", []):
                if item.get("type") == "message":
                    res_text = item.get("content", "").strip()
                    break
            log_line_src = f"SRC: {current_text}"
            log_line_raw = f"RAW: {res_text}"
            log_fh.write(f"{log_line_src}\n{log_line_raw}\n")
            log_fh.flush()
            return res_text
        except Exception as e:
            time.sleep(1.0 * (attempt + 1))
            if attempt == MAX_RETRY - 1:
                err_msg = f"ERR:本条翻译多次失败: {str(e)}, 原文:{current_text[:60]}"
                log_fh.write(f"{err_msg}\n")
                log_fh.flush()
                print(f"\n⚠️{err_msg}")
                return ""
    return ""

def furi_one(system_prompt: str,
             src_text: str,
             model_identifier: str,
             log_fh):
    """振假名独立调用，不带任何上文参考上下文"""
    user_content = src_text
    payload = {
        "model": model_identifier,
        "system_prompt": system_prompt,
        "input": user_content,
        "temperature": TEMPERATURE,
        "max_output_tokens": MAX_OUTPUT_TOKENS,
        "stream": False,
        "store": False
    }
    url = f"{API_NATIVE_BASE}/chat"
    for attempt in range(MAX_RETRY):
        try:
            resp = requests.post(url, json=payload, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
            j = resp.json()
            res_text = ""
            for item in j.get("output", []):
                if item.get("type") == "message":
                    res_text = item.get("content", "").strip()
                    break
            log_fh.write(f"FURI‑SRC: {src_text}\nFURI‑RAW: {res_text}\n")
            log_fh.flush()
            return res_text
        except Exception as e:
            time.sleep(1.0 * (attempt + 1))
            if attempt == MAX_RETRY -1:
                err_msg = f"FURI‑ERR:振假名生成多次失败: {str(e)},原文:{src_text[:60]}"
                log_fh.write(f"{err_msg}\nFURI‑RAW: (empty‑fallback‑original)\n")
                log_fh.flush()
                print(f"\n⚠️{err_msg}")
                return ""
    return ""

def parse_srt_text(raw_text: str):
    import pysrt
    lines = [line.rstrip("\r") for line in raw_text.splitlines()]
    blocks = []
    cur_block = []
    for line in lines:
        if line.isdigit():
            if cur_block:
                blocks.append("\n".join(cur_block))
            cur_block = [line]
        else:
            cur_block.append(line)
    if cur_block:
        blocks.append("\n".join(cur_block))
    fixed_srt = "\n\n".join(blocks)
    srt_subs = pysrt.from_string(fixed_srt)
    return list(srt_subs)

def process_single_file(input_path: Path,
                        lang: str,
                        jobs: int,
                        model_key: str,
                        aspect_preset: dict,
                        log_fh,
                        enable_furi: bool):
    output_path = input_path.with_name(f"{input_path.stem}_{lang}.ass")
    print(f"\n===== 处理文件：{input_path} =====")
    print(f"📄 输出文件自动生成: {output_path}")
    raw_text = input_path.read_text(encoding="utf-8")
    items = parse_srt_text(raw_text)
    print(f"📖 手动解析SRT完成，共 {len(items)} 条字幕")
    translated_results = []
    source_text_list = []
    ref_buffer = []
    group_cache = dict()  # key:原始strip文本 ->译文
    furi_cache = dict() if enable_furi else None

    pbar = tqdm(
        total=len(items),
        desc="翻译进度",
        file=sys.stderr,
        leave=True,
        dynamic_ncols=True
    )
    for sub in items:
        current_raw = sub.text.strip()
        ref = ref_buffer[-SLIDING_WINDOW_SIZE:]

        # -------- 翻译流程，原有逻辑完全不变 --------
        use_cached_trans = False
        if MERGE_SAME_TEXT and len(current_raw) <= MAX_MERGE_TEXT_LEN:
            if current_raw in group_cache:
                result = group_cache[current_raw]
                use_cached_trans = True
            else:
                result = translate_one(
                    system_prompt=LANG_PROMPTS[lang],
                    ref_texts=ref,
                    current_text=current_raw,
                    model_identifier=model_key,
                    log_fh=log_fh
                )
                group_cache[current_raw] = result
        else:
            result = translate_one(
                system_prompt=LANG_PROMPTS[lang],
                ref_texts=ref,
                current_text=current_raw,
                model_identifier=model_key,
                log_fh=log_fh
            )
        if use_cached_trans:
            log_line_src = f"SRC: {current_raw}"
            log_line_raw = f"RAW(CACHED): {result}"
            log_fh.write(f"{log_line_src}\n{log_line_raw}\n")
            log_fh.flush()
        translated_results.append(result)
        ref_buffer.append(sub.text.strip())

        # -------- 振假名分支 --------
        final_src_text = sub.text
        if enable_furi and furi_cache is not None:
            use_cached_furi = False
            annotated = ""
            if MERGE_SAME_TEXT and len(current_raw) <= MAX_MERGE_TEXT_LEN and current_raw in furi_cache:
                annotated = furi_cache[current_raw]
                use_cached_furi = True
            else:
                annotated = furi_one(
                    system_prompt=FURI_PROMPT,
                    src_text=current_raw,
                    model_identifier=model_key,
                    log_fh=log_fh
                )
                if MERGE_SAME_TEXT and len(current_raw) <= MAX_MERGE_TEXT_LEN:
                    furi_cache[current_raw] = annotated
            if use_cached_furi:
                log_fh.write(f"FURI‑SRC: {current_raw}\nFURI‑RAW(CACHED): {annotated}\n")
                log_fh.flush()
            # 空结果回退原始文本
            if annotated.strip():
                final_src_text = annotated
            else:
                final_src_text = sub.text
        source_text_list.append(final_src_text)
        pbar.update(1)
    pbar.close()

    ass_text = build_ass_content(
        srt_items=items,
        translated_list=translated_results,
        source_text_list=source_text_list,
        playres_x=aspect_preset["playres_x"],
        playres_y=aspect_preset["playres_y"],
        wrap_style=aspect_preset["wrap_style"],
        style_source=aspect_preset["style_source"],
        style_target=aspect_preset["style_target"]
    )
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(ass_text)
    print(f"✅ ASS输出完成 → {output_path.resolve()}")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("srt_files", nargs="*", help="一个或多个srt字幕文件路径(位置参数，无需‑i)")
    parser.add_argument("-l", "--lang", default="en", choices=["cn", "en", "ja", "ko"],
                        help="目标语种 en/ja/ko/cn 默认en")
    parser.add_argument("-J", "--jobs", type=int, default=1, help="【同步版本无效，保留参数兼容旧命令】单文件内部并发请求数，默认1串行")
    parser.add_argument("-M", "--model-index", type=int, default=0, help="内置模型列表下标，默认0")
    parser.add_argument("-A", "--aspect", default="9:16", choices=["9:16", "16:9"],
                        help="画幅预设 9:16竖屏(默认) / 16:9横屏")
    parser.add_argument("-k", "--keep", action="store_true", help="keep：正常结束后保留/tmp/srt_trans_ass.log；不加‑k任务成功完成自动删除日志")
    parser.add_argument("-f", "--furi", action="store_true", help="对源字幕SRC调用LM生成漢字(かんじ)格式振假名；源文本请求不携带上文参考上下文")
    args = parser.parse_args()

    if not args.srt_files:
        parser.print_help()
        raise SystemExit(1)

    enable_furi_flag = args.furi

    # 确保temp目录存在
    TEMP_DIR.mkdir(exist_ok=True)
    log_fh = open(TEMP_LOG_PATH, "w", encoding="utf-8")
    if args.model_index < 0 or args.model_index >= len(MODEL_KEYS):
        print(f"❌ model‑index 越界。合法下标范围:0~{len(MODEL_KEYS)-1}")
        for i, k in enumerate(MODEL_KEYS):
            print(f"  [{i}] {k}")
        log_fh.close()
        raise SystemExit(1)
    target_model_key = MODEL_KEYS[args.model_index]
    aspect_preset = ASPECT_PRESETS[args.aspect]
    input_paths: list[Path] = []
    for fpath in args.srt_files:
        p = Path(fpath)
        if not p.is_file():
            print(f"❌ 文件不存在：{fpath}")
            log_fh.close()
            raise SystemExit(1)
        input_paths.append(p)
    check_lmstudio_connect()
    all_models = get_loaded_model_list()
    all_keys = {m["key"] for m in all_models}
    if target_model_key not in all_keys:
        log_fh.close()
        raise SystemExit(f"❌脚本内置模型key {target_model_key} 在LM‑Studio返回模型列表不存在，请核对MODEL_KEYS")
    model_meta = next(m for m in all_models if m["key"] == target_model_key)
    loaded_instances = model_meta.get("loaded_instances", [])
    if len(loaded_instances) == 0:
        load_model(target_model_key)
    else:
        print(f"✅ 模型 {target_model_key} 已经处于加载状态，复用")
    for in_path in input_paths:
        process_single_file(
            input_path=in_path,
            lang=args.lang,
            jobs=args.jobs,
            model_key=target_model_key,
            aspect_preset=aspect_preset,
            log_fh=log_fh,
            enable_furi=enable_furi_flag
        )
    # 传入全部模型列表，逐个卸载instance_id
    all_models = get_loaded_model_list()
    unload_all_models(all_models)
    log_fh.close()
    if not args.keep:
        if TEMP_LOG_PATH.exists():
            TEMP_LOG_PATH.unlink()
            print(f"🧹 临时日志已自动删除（使用 -k 参数可保留日志 {TEMP_LOG_PATH}")
    else:
        print(f"💾 keep模式，日志已保留：{TEMP_LOG_PATH.resolve()}")

if __name__ == "__main__":
    import pysrt
    main()

