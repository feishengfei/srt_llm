# srt_trans_ass
本地 LM‑Studio 驱动的 SRT → ASS 双语字幕转换工具。
读取 srt / srt.txt 字幕文件，调用本地大模型完成翻译，输出标准 ASS 双语字幕，支持竖屏 `9:16`、横屏 `16:9` 两套字幕样式预设。
> 特性
- 兼容格式不标准、条目之间缺少空行的 srt / srt.txt 转写字幕
- 双语 ASS：Source 中文，Target 译文；中文底边锚点向上膨胀，外文顶边锚点向下膨胀，长文本换行不会互相重叠窜位
- 内置两套画幅预设：竖屏短视频 `9:16`(1080×1920)、横屏影片 `16:9`(1920×1080)
- 支持多目标语种：`en`英语 / `ja`日语 / `ko`韩语 / `cn`中文
- LM‑Studio 本地推理，不上传字幕到外网
- 任务结束自动卸载模型释放显存
- 内置临时日志机制，可选择保留原文/译文对照日志

## 依赖安装
```bash
pip install pysrt tqdm requests
```

## 前置条件
1. 启动 LM‑Studio，本地加载你在脚本 `MODEL_KEYS` 配置列表内的模型；
2. LM‑Studio 开启本地API服务，默认地址 `localhost:1234`；
3. 输入源：`.srt` / `.srt.txt` 字幕文件，带时间轴。

## 命令行参数
```
usage: srt_trans_ass.py [-h] [-l {cn,en,ja,ko}] [-J JOBS] [-M MODEL_INDEX] [-A {9:16,16:9}] [-k] [srt_files ...]
positional arguments:
  srt_files             一个或多个srt字幕文件路径(位置参数，无需‑i)

options:
  -h, --help            show this help message and exit
  -l, --lang {cn,en,ja,ko}
                        翻译目标语种 en/ja/ko/cn，默认 en
  -J, --jobs JOBS       【同步版本无效，保留参数兼容旧命令】单文件内部并发请求数，默认 1
  -M, --model-index MODEL_INDEX
                        脚本内置MODEL_KEYS模型列表下标，默认 0
  -A, --aspect {9:16,16:9}
                        画幅预设：9:16竖屏(默认) / 16:9横屏
  -k, --keep            keep：正常结束后保留临时日志 ./temp/srt_trans_ass.log；不加‑k，任务成功完成自动删除日志；程序异常崩溃日志会保留用于排查问题
```

## 使用示例
### 示例1：默认竖屏9:16，翻译成英文（成功完成自动清理临时日志）
```bash
python3 ./srt_trans_ass.py 明代_刘元卿_多忧者.srt.txt -l en
```
输出：`明代_刘元卿_多忧者_en.ass`

### 示例2：横屏16:9，翻译成日语，保留原文译文对照日志
```bash
python3 ./srt_trans_ass.py story.srt -l ja -A 16:9 -k
```
输出：`story_ja.ass`，日志保存至 `./temp/srt_trans_ass.log`

### 示例3：同时处理多个字幕文件，指定模型下标并保留日志
```bash
python3 ./srt_trans_ass.py file1.srt file2.srt -l en -M 1 -A 9:16 -k
```

### 实时查看保留的日志（另开终端）
```bash
tail -f ./temp/srt_trans_ass.log
```

## 输出说明
- 输出ASS与输入文件同目录，命名格式 `{原文件名}_{语种}.ass`
- Script Info 自动写入对应画幅 PlayResX/Y、`WrapStyle:1`
- Style 内置两套预设，**中文 Source、译文 Target 使用分离锚点**，长文本换行不会互相覆盖。
- 临时日志：程序运行时写入 `./temp/srt_trans_ass.log`；**不加‑k：任务正常结束自动删除；带‑k：永久保留；异常崩溃不删除日志，方便排错；每次运行会覆盖旧日志内容，不会追加**。

## 修改字幕样式
编辑脚本内 `ASPECT_PRESETS` 字典，可以修改：字号、颜色、描边、MarginV边距、字体等ASS全部样式参数。

## 注意事项
1. `-J` 并发数，MLX本地模型建议保持 `1`，过高并发会造成模型报错、乱码输出；
2. 脚本结束会调用 LM‑Studio API 卸载模型释放显存；
3. 输入srt如果是语音转写输出的txt，允许条目之间没有空行，脚本内置手动SRT分块解析；
4. ASS 硬烧录建议使用 ffmpeg，播放器可使用 IINA / mpv。
5. temp目录由脚本自动创建，无需手动建立。

## 常见问题
> Q：卸载模型提示 415 警告
A：脚本已经修复该问题，如仍出现属于LM‑Studio接口本身兼容提示，不影响字幕输出。

> Q：翻译返回空字符串
A：检查LM‑Studio模型是否已经加载；降低并发`-J 1`；调高`MAX_TOKENS`参数。

> Q：没有看到 temp/srt_trans_ass.log 文件
A：默认不加 `-k` 参数，任务成功完成会自动删除该日志；需要查看日志请运行时带上 `-k`。
