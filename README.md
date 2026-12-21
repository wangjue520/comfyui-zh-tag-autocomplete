# comfyui-zh-tag-autocomplete

ComfyUI 中文标签补全：在节点的文本框里**直接打中文**，弹出对应的 Danbooru 英文标签供选择；也可以把整段中文提示词**一键翻译**成标签。字典里没有的中文（包括整句描述）用谷歌或 DeepSeek 翻译，适合 Anima 这类能理解自然语言的模型。

SD WebUI / Forge 版本见 [sd-webui-zh-tag-autocomplete](https://github.com/wangjue520/sd-webui-zh-tag-autocomplete)。

- 收录 Danbooru 图数 ≥50 的 **125,778** 个标签，每个标签带中文名与多个中文同义词
- 通用标签收录口语化说法，例如 `head_out_of_frame` ← 头部出画框 / 头部在画面外 / 没拍到头…；说法不完全一致时也会模糊匹配
- 角色、作品支持译名、简称和社区昵称，例如 `saber_(fate)` ← 吾王 / 呆毛王 / 骑士王

---

## 安装

**ComfyUI-Manager**：「Install via Git URL」填入 `https://github.com/wangjue520/comfyui-zh-tag-autocomplete`

**git**：

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/wangjue520/comfyui-zh-tag-autocomplete
```

**压缩包**：下载 ZIP 解压到 `ComfyUI/custom_nodes/`，确保结构为 `custom_nodes/comfyui-zh-tag-autocomplete/__init__.py`。

装好后重启 ComfyUI。不需要安装任何 Python 依赖。

---

## 使用

### 1. 中文补全

在任意节点的多行文本框（CLIP 文本编码等）里输入中文，输入法上屏后弹出候选：

| 按键 | 作用 |
| --- | --- |
| ↑ / ↓ | 上下选择 |
| PageUp / PageDown | 翻 5 项 |
| Enter / Tab | 插入选中的标签 |
| Esc | 关闭候选，这一段保留中文（打逗号时也不实时翻译） |
| 鼠标点击 | 插入该标签 |

- 候选按「完全匹配 → 开头匹配 → 包含 → 模糊匹配」排序，同级按 Danbooru 图数从多到少排列
- 分类颜色：蓝 = 通用，绿 = 角色，紫 = 作品，橙 = 元标签，红 = 画师，青 = 机器翻译
- 字典匹配不到或不够准时，会自动请求机器翻译，出现一条「翻译」候选（如 `头部在画面外` → `head out of frame`）；译文正好是某个标签时，该标签会被置顶
- 支持新旧两种节点界面（画布节点 / Vue 节点）

### 2. 实时翻译

打完一段中文再打逗号（`,` `，` `、`）或换行，前一段中文会**原地换成英文**，之后可以直接手改：

```
黑丝，            → black thighhighs, 
一个女孩坐在窗边看书， → a girl sitting by the window reading a book, 
```

字典能查到的用标签，查不到的（包括整句描述）用机器翻译；翻译失败时保留中文。某一段想保留中文时，在打逗号前按一下 Esc；带引号（"" “” 「」）的那段是要画进图里的字，不会翻译。工作流里给节点加属性 `zhKeepChinese: true`（如 MOSS 这类直接看懂中文的模型），这个节点的框就不做实时翻译。「实时翻译」默认开启，可在设置里关闭；关闭时仍可使用 Alt+T、右键菜单或翻译节点手动转换。

### 3. 一键中译英

框里已有的中文，三种方式一次转换：

- 在文本框里按 **Alt+T**
- 节点右键菜单 →「中文 → 英文标签」（翻译该节点所有文本）
- 使用下面的节点，在运行时翻译

```
黑丝，头部在画面外、(一个女孩坐在窗边看书:1.2), <lora:xxx:0.8>
→ black thighhighs, head out of frame, (a girl sitting by the window reading a book:1.2), <lora:xxx:0.8>
```

权重 `(xx:1.2)`、`[xx]`、`{xx}` 和 `<lora:…>` 保持不变。中文与英文 tag 连写且没有逗号时，只翻译中文部分，英文 tag 原样保留，例如 `黑丝1girl` → `black thighhighs 1girl`。

### 4. 撤回和开关

- **撤回**：在文本框里按 **Alt+W**，或节点右键菜单 →「撤回中文翻译」，把上一次实时翻译 / 一键翻译 / 候选插入换回中文。可以连续撤回，之后又打的字会保留；那段已经被手改过的会跳过。光标在框里时 Ctrl+Z 也能撤销
- 撤回的那段中文会一直保留，不会再被实时翻译；需要翻译时按 Alt+T
- **开关**：在页面任意位置按 **Alt+Q** 开 / 关实时翻译，状态会存进设置；候选补全和 Alt+T 照常可用。设置里可改成开关整个插件。关着时 Alt+W 仍能撤回之前的翻译

### 5. 节点

在「conditioning / 中文标签」下：

| 节点 | 输入 | 输出 |
| --- | --- | --- |
| 中文提示词翻译 | 文本、翻译引擎 | 英文提示词（STRING） |
| CLIP 文本编码（中文） | CLIP、文本、翻译引擎 | 条件、英文提示词 |

文本框里保留中文，运行时才翻译，方便以后修改（这两个节点的框里不做实时翻译，候选补全照常可用）。翻译引擎可选「跟随设置 / 谷歌 / DeepSeek / 仅字典」。

---

## 示例工作流

在 [`example_workflows/`](example_workflows) 里，装好插件后也能在 ComfyUI 的「模板」里找到（自定义节点分类下）：

| 工作流 | 内容 |
| --- | --- |
| `Anima_中文提示词体验.json` | 最简 Anima 文生图，用来体验中文补全和实时翻译 |
| `Anima_全功能工作流_原生采样_中文_CN.json` | 原生 KSampler + 两段放大 + 脸/手等 4 个局部重绘 + Anima ControlNet-LLLite，用「功能开关」面板一键开关各分组 |

两个工作流都用 Anima 模型：`anima_baseV10`（diffusion_models）、`qwen306BBaseAnima_1`（text_encoders）、`qwenImageVAE`（vae），文件名不同时在加载器里改选即可。全功能工作流需要的其他插件和 ControlNet 权重的下载地址写在工作流的「说明」节点里，其中 rgthree、Impact Pack / Subpack、controlnet_aux 可以用 Manager 的「安装缺失节点」一键安装。

---

## 设置

「设置」→「中文标签补全」：

| 选项 | 默认 | 说明 |
| --- | --- | --- |
| 启用中文标签补全 | 开 | 总开关 |
| 候选数量上限 | 12 | 5–50 |
| 下划线替换为空格 | 开 | `long_hair` → `long hair` |
| 转义括号 | 开 | `saber_(fate)` → `saber \(fate\)` |
| 插入后自动追加逗号 | 开 | |
| 输入英文时也弹出补全 | 自动 | 自动：已启用 pysssss 自动补全时英文交给它，避免两个弹窗抢按键 |
| 候选中包含画师标签 | 开 | |
| 实时翻译 | 开 | 打下逗号/换行时把前一段中文原地换成英文 |
| 一键翻译快捷键 | Alt+T | |
| 开关自动翻译的快捷键 | Alt+Q | 留空则不用 |
| 开关快捷键管哪些 | 只管实时翻译 | 也可选「整个插件」 |
| 撤回快捷键 | Alt+W | 留空则不用 |
| 翻译引擎 | 谷歌 | 谷歌：免费免 key 的网页接口（非官方，可能被限流）；DeepSeek：国内直连，懂提示词，倾向于直接给出标签写法，按量计费但单次花费极低；关闭：只用字典。DeepSeek 失败时自动改用谷歌 |
| 谷歌翻译使用的代理 | 空 | 国内网络需填代理，如 `http://127.0.0.1:7890` |
| DeepSeek API Key | 空 | 在这里填 Key（插件不读环境变量） |
| DeepSeek 接口地址 / 模型名 | `https://api.deepseek.com` / `deepseek-flash` | 也可填其他 OpenAI 兼容接口 |

翻译相关设置会同步保存到插件目录的 `config.json`，节点运行时也使用这份设置。

在线翻译用不了时，界面右下角会说明原因并告诉你去哪里改（点提示可以直接打开设置）：没填翻译 API 而谷歌翻译又连不上（国内没开梯子的默认情况）会提醒填写 DeepSeek API Key；选了 DeepSeek 但没填 Key、Key 不对、余额不足也各有提示；真的断网才显示「无网络连接」。这时插件自动进入纯本地模式 60 秒：本地词典补全和翻译继续可用，词典未收录的中文原样保留，不会中断节点运行。并发翻译共享一次失败结果，不会逐个等待超时；60 秒后自动尝试恢复在线翻译，修改翻译设置会立即重新尝试。

注意：代理是在运行 ComfyUI 的机器上生效，浏览器能开梯子不代表 Python 后端会自动使用同一个代理。谷歌连不上时，在设置中填写本机代理地址（例如 `http://127.0.0.1:7890`），或把引擎改为「关闭」彻底只使用本地词典。

---

## 数据与许可

- 代码：MIT License
- 字典数据与制作脚本见 [danbooru-zh-dict](https://github.com/wangjue520/danbooru-zh-dict)；标签与别名来自 Danbooru，中文底稿来自 [amenorira/danbooru-tags-data-zh](https://github.com/amenorira/danbooru-tags-data-zh)（MIT），同义词扩展由大模型生成
- 字典包含成人内容标签的翻译
