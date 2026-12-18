#!/usr/bin/env python3
"""
batch_srt_2_ass_wrapper.py
批量扫描目录递归查找 *.srt，调用 srt_trans_ass 的处理函数批量生成双语ass字幕
用法示例：
# 单个目录递归，翻译为日语，竖屏9:16，开启振假名
python3 batch_srt_2_ass_wrapper.py ~/videos/subtitle_dir -l ja -A 9:16 -f

# 多个目录批量，横屏16:9，保留临时日志
python3 batch_srt_2_ass_wrapper.py ~/dir1 ~/dir2 -l cn -A 16:9 -k
"""
import argparse
from pathlib import Path
# 复用原有业务逻辑，不复制翻译代码
from srt_trans_ass import (
    process_single_file,
    check_lmstudio_connect,
    get_loaded_model_list,
    load_model,
    unload_all_models,
    TEMP_DIR,
    TEMP_LOG_PATH,
    ASPECT_PRESETS,
    MODEL_KEYS
)

def main():
    parser = argparse.ArgumentParser(
        description="Wrapper：传入一个/多个目录，递归扫描 *.srt，批量生成双语ASS字幕",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    # 位置参数：一个或多个目标目录，递归扫描子文件夹
    parser.add_argument(
        "directories",
        nargs="+",
        help="一个或者多个目标目录，会递归扫描子文件夹下所有 *.srt"
    )

    # 透传给底层 srt_trans_ass 的全部参数
    parser.add_argument("-l", "--lang", default="en", choices=["cn", "en", "ja", "ko"],
                        help="目标语种 en/ja/ko/cn")
    parser.add_argument("-J", "--jobs", type=int, default=1,
                        help="【同步版本无效，保留参数兼容旧命令】单文件内部并发请求数")
    parser.add_argument("-M", "--model-index", type=int, default=0,
                        help="内置模型列表下标")
    parser.add_argument("-A", "--aspect", default="9:16", choices=["9:16", "16:9"],
                        help="画幅预设 9:16竖屏 / 16:9横屏")
    parser.add_argument("-k", "--keep", action="store_true",
                        help="keep：正常结束后保留/tmp/srt_trans_ass.log；不加‑k任务成功完成自动删除日志")
    parser.add_argument("-f", "--furi", action="store_true",
                        help="对源字幕调用LM生成漢字(かんじ)格式振假名")

    args = parser.parse_args()

    # 校验输入目录
    dir_paths: list[Path] = []
    for d_str in args.directories:
        p = Path(d_str).expanduser().resolve()
        if not p.is_dir():
            raise SystemExit(f"❌ 不是有效目录: {p}")
        dir_paths.append(p)

    # 递归收集全部 *.srt
    all_files: list[Path] = []
    glob_pattern = "**/*.srt"
    for scan_dir in dir_paths:
        print(f"\n🔍递归扫描目录：{scan_dir.resolve()}  pattern={glob_pattern}")
        items = scan_dir.rglob(glob_pattern)
        for item in items:
            if item.is_file():
                all_files.append(item)

    if not all_files:
        print("⚠️ 所有目录下没有匹配到任何 *.srt 文件，直接退出。")
        return

    print(f"\n✅ 一共收集到 {len(all_files)} 个待处理srt文件：")
    for f in all_files:
        print(f"   {f}")

    # 校验model‑index合法性
    if args.model_index < 0 or args.model_index >= len(MODEL_KEYS):
        print(f"❌ model‑index 越界。合法下标范围:0~{len(MODEL_KEYS)-1}")
        for i, k in enumerate(MODEL_KEYS):
            print(f"  [{i}] {k}")
        raise SystemExit(1)
    target_model_key = MODEL_KEYS[args.model_index]
    aspect_preset = ASPECT_PRESETS[args.aspect]

    # 准备日志文件（复用srt_trans_ass的全局日志路径）
    TEMP_DIR.mkdir(exist_ok=True)
    log_fh = open(TEMP_LOG_PATH, "w", encoding="utf-8")

    # LM‑Studio 连接 & 模型加载（只做一次，批量全部文件复用模型）
    try:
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

        success_count = 0
        fail_count = 0
        # 逐个处理srt文件
        for srt_path in all_files:
            try:
                process_single_file(
                    input_path=srt_path,
                    lang=args.lang,
                    jobs=args.jobs,
                    model_key=target_model_key,
                    aspect_preset=aspect_preset,
                    log_fh=log_fh,
                    enable_furi=args.furi
                )
                success_count += 1
            except Exception as e:
                print(f"\n❌ 文件处理失败 [{srt_path.name}] : {str(e)}")
                import traceback
                traceback.print_exc()
                fail_count += 1

        # 批量全部完成，卸载模型实例
        all_models = get_loaded_model_list()
        unload_all_models(all_models)

    finally:
        log_fh.close()
        # 日志清理逻辑，和原脚本保持一致
        if not args.keep:
            if TEMP_LOG_PATH.exists():
                TEMP_LOG_PATH.unlink()
                print(f"\n🧹 临时日志已自动删除（使用 -k 参数可保留日志 {TEMP_LOG_PATH}")
        else:
            print(f"\n💾 keep模式，日志已保留：{TEMP_LOG_PATH.resolve()}")

    print(f"\n{'='*70}")
    print(f"🏁Wrapper批量全部结束；成功：{success_count} 个，失败：{fail_count} 个")
    print(f"{'='*70}")
    if fail_count > 0:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
