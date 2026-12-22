---
name: "AI 智能营销与获客系统"
description: "个人维护者按工作区和配置范围核对开关设置、实际状态与变更记录的中文控制台。"
colors:
  primary: "#08695f"
  hover: "#06584f"
  mint: "#def1eb"
  ink: "#132e39"
  muted: "#526974"
  canvas: "#f4f7f7"
  paper: "#ffffff"
  line: "#d7e2e4"
  hair: "#e7eeef"
  warm: "#935010"
  danger: "#a43a2b"
  "off": "#485e66"
  save-bar: "#123940"
  save-action: "#baf0d8"
  version-bg: "#edf3f4"
  version-ink: "#365b67"
  nav-active: "#e8f5f0"
  segment: "#eef3f4"
  danger-bg: "#fff8f6"
  focus: "#26867e"
typography:
  headline:
    fontSize: "1.8rem"
    fontWeight: 650
    lineHeight: 1.36
    letterSpacing: "-0.02em"
  title:
    fontSize: "1.2rem"
    fontWeight: 650
    lineHeight: 1.36
  feature:
    fontSize: "0.99rem"
    fontWeight: 620
    lineHeight: 1.36
  body:
    fontFamily: "'Microsoft YaHei UI', 'PingFang SC', 'Noto Sans CJK SC', system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.55
  description:
    fontSize: "0.86rem"
    fontWeight: 400
    lineHeight: 1.5
  button:
    fontSize: "0.93rem"
    fontWeight: 550
    lineHeight: 1.55
  label:
    fontSize: "0.94rem"
    fontWeight: 550
    lineHeight: 1.55
  small:
    fontSize: "0.82rem"
    fontWeight: 400
    lineHeight: 1.55
  version:
    fontSize: "0.83rem"
    fontWeight: 600
    lineHeight: 1.55
rounded:
  marker: "6px"
  control: "8px"
  message: "9px"
  paper: "14px"
  dialog: "16px"
spacing:
  tight: "4px"
  compact: "8px"
  group: "12px"
  field: "16px"
  table: "24px"
  form: "28px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.paper}"
    rounded: "{rounded.control}"
    padding: "8px 13px"
    typography: "{typography.button}"
  button-primary-hover:
    backgroundColor: "{colors.hover}"
  button-default:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "8px 13px"
    typography: "{typography.button}"
  button-danger:
    backgroundColor: "{colors.danger-bg}"
    textColor: "{colors.danger}"
    rounded: "{rounded.control}"
    padding: "8px 13px"
    typography: "{typography.button}"
  button-text:
    textColor: "{colors.primary}"
    rounded: "{rounded.control}"
    padding: "5px"
    typography: "{typography.button}"
  button-icon:
    textColor: "{colors.muted}"
    rounded: "{rounded.control}"
    padding: "5px"
  input:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "10px 12px"
    width: "100%"
  nav-current:
    backgroundColor: "{colors.nav-active}"
    textColor: "{colors.primary}"
    rounded: "{rounded.control}"
    padding: "9px 14px"
  version:
    backgroundColor: "{colors.version-bg}"
    textColor: "{colors.version-ink}"
    rounded: "{rounded.marker}"
    padding: "3px 9px"
    typography: "{typography.version}"
  paper:
    backgroundColor: "{colors.paper}"
    rounded: "{rounded.paper}"
  segment:
    backgroundColor: "{colors.segment}"
    rounded: "{rounded.control}"
    padding: "3px"
  segment-on:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.paper}"
    rounded: "{rounded.marker}"
    padding: "6px"
  segment-off:
    backgroundColor: "{colors.off}"
    textColor: "{colors.paper}"
    rounded: "{rounded.marker}"
    padding: "6px"
  save-bar:
    backgroundColor: "{colors.save-bar}"
    textColor: "{colors.paper}"
    rounded: "{rounded.paper}"
    padding: "12px 14px 12px 23px"
  dialog:
    rounded: "{rounded.dialog}"
    padding: "25px 28px"
    width: "min(510px, calc(100% - 32px))"
---

# Design System: AI 智能营销与获客系统

## Overview

**Creative North Star: "配置核对表"**

维护者先确认工作区和配置范围，再逐行比较当前生效状态与本次设置。两个值可以不同。比如选了“开启”，依赖尚未满足时，状态仍可能是“待依赖”。界面把原因和可追查的依赖放在功能说明下方。

登录页用深墨绿色底和线条图案标出产品入口。进入控制台后，浅灰底托住连续的白色工作面，细线分隔各项。修改时，行内标记和底部操作栏同时出现。预览把直接修改与连带影响列在一起，保存后提供版本号，供维护者回到变更记录核对。

**主要特征**

- 一行同时呈现用途、实际状态、当前范围设置和可用的暂停操作。
- 文字说明状态，颜色和圆点帮助扫读，来源和到期时间按需补充。
- 桌面并排对照，手机分两行保留对应关系。

## Colors

青绿色用于可执行的主操作和选中状态，灰蓝色帮助区分正文与补充信息。琥珀色和砖红色用于需要留意的状态。

### Primary

- **主操作青绿**（`#08695f`）用于主要按钮、已选“开启”和文字操作。主按钮悬停时加深至 `#06584f`，按下时加深至 `#054840`。
- **薄荷绿**（`#def1eb`）衬托范围说明和成功反馈。当前导航页采用更浅的底色（`#e8f5f0`），模块目录选中行采用 `#d9efea`。
- **状态色**配合中文标签。“已开启”用青绿文字（`#046756`），“待依赖”及其说明用琥珀色（`#935010`），“已暂停”用砖红色（`#a43a2b`）。错误提示使用浅红底（`#fcece8`）和深红字（`#8e3023`）。

### Neutral

- **深墨青**（`#132e39`）用于标题与正文。说明、来源和时间使用灰蓝（`#526974`）。“未开启”和“已关闭”共用灰蓝状态色，靠文字区分。
- **浅灰底**（`#f4f7f7`）承载白色工作面。外框线（`#d7e2e4`）深于行间细线（`#e7eeef`）。

**The 状态与设置分列 Rule.** 状态文字读取已加载的配置，三段按钮显示当前选择。改动尚未保存时，用“待保存”明确标记，保留原生效状态。

## Typography

正文、控件和标题共用中文无衬线字体。字体依次为 Microsoft YaHei UI、PingFang SC、Noto Sans CJK SC、system-ui、sans-serif。根字号为 15px，行高为 1.55，数字启用等宽排列，便于比较版本、数量和时间。

### Hierarchy

- **页面标题**（1.8rem，650，行高 1.36，字距 −0.02em）说明当前任务。手机缩至 1.5rem。登录表单标题单独使用 2rem，手机为 1.72rem。
- **模块和对话框标题**（1.2rem，650，行高 1.36）统领内容。功能名称（0.99rem，620）紧贴用途说明（0.86rem，行高 1.5），两者相隔 4px。
- **字段与操作**使用相近字号。标签为 0.94rem，常规按钮为 0.93rem，字重均为 550。三段按钮缩至 0.86rem，选中后加重至 620。
- **辅助信息**使用 0.82rem。版本与角色标记为 0.83rem、600。较长的名称与说明允许换行。

## Layout

登录页在桌面分为 44% 的深色图案区和余下的白色表单区，表单最宽 375px。控制台顶栏与正文共享中轴，宽度取 1392px 和视窗宽度减 96px 中较小者。顶栏至少高 70px。历史、工作区和账号页内容最宽 930px，修改密码表单最宽 560px。

功能开关页的模块目录宽 225px，距右侧设置列表 25px。目录贴近视窗上方 14px，超高时独立滚动。列表的工具栏、模块标题、表头和内容行左右各留 24px。设置行至少高 83px，四列依次为可伸缩的功能说明、130px 的生效状态、172px 的设置和 34px 的操作，列距 18px。

| 视窗宽度 | 布局变化 |
| --- | --- |
| ≤ 1150px | 两侧各留 26px，目录缩至 194px，栏距 16px。状态和设置列缩至 94px 与 158px，隐藏顶栏账号文字。 |
| ≤ 940px | 顶部导航另起一行。模块目录改为通栏下拉框，设置列表独占一行。登录页图案区缩至 38%。 |
| ≤ 700px | 两侧各留 16px，导航采用四等分文字布局。搜索框独占一行。隐藏表头，每项上排显示用途和状态，下排显示三段按钮和可用的暂停操作。登录页改为上方品牌条和下方表单。 |

## Elevation & Depth

**The 连续工作面 Rule.** 相邻功能和历史条目共用白底与细分隔线。阴影只出现在分段选中项、草稿栏和对话框。

### Shadow Vocabulary

- 分段选中项用短阴影（`0 1px 3px #102b3330`），从浅灰槽中突出。
- 固定草稿栏用中等阴影（`0 10px 30px #12394035`），桌面距底部 22px，手机为 10px。
- 对话框用较宽阴影（`0 18px 60px #0d293535`），遮罩颜色为 `#112e3b68`。打开时锁定背景滚动。

按钮背景、文字和边框的过渡耗时 0.14 秒。对话框从下方 5px、透明度 0.3 进入，耗时 0.18 秒，采用 ease-out。系统要求减少动态效果时关闭过渡和动画。

## Shapes

工作面与草稿栏共用 14px 圆角，对话框为 16px。常规按钮、输入框、选择框和分段槽为 8px，分段选项、版本和角色标记为 6px，反馈条为 9px。状态圆点直径 7px。常用线性图标为 18px，线宽 1.75，文字按钮和单项暂停图标缩至 16px。

## Components

### 登录与表单

登录页只呈现本机账号入口。账号和密码字段保留外部标签，密码显隐按钮的可访问名称随状态变化。登录输入框与提交按钮至少高 48px，提交时显示“正在登录…”。

普通输入框使用白底、1px 灰边和上下 10px、左右 12px 的内边距。相邻表单标签通常相隔 16px。键盘焦点使用 3px 青绿轮廓，向外偏移 3px。输入框和选择框获得焦点时使用 2px 主色轮廓，偏移 1px。表单错误在操作区域内显示，并以 `role="alert"` 提醒。

### 顶栏与目录

工作区选择器在品牌标识之后，随后是功能开关、变更记录、工作区管理和账号安全。变更记录按读取权限显示。导航用 `aria-current="page"` 标明当前页，目录用 `aria-pressed` 标明选中模块。搜索或筛选时覆盖全部模块，标题同步切换为“全部模块”，并提供“返回模块”。没有匹配项时提供“清除搜索与筛选”。

### 操作按钮

常规按钮至少高 39px，内边距上下 8px、左右 13px。主操作使用青绿底白字，次操作使用白底灰边。确认暂停采用浅红底、砖红字，悬停时底色加深。文字和图标按钮使用透明底，悬停时显示薄荷绿底。纯图标按钮至少为 34px 见方，并提供可访问名称。禁用按钮不透明度为 0.54。

### 范围与开关

范围表单提供工作区、品牌、渠道、账号、活动和单次运行六种层级。工作区之外需要标识，可指定的上级范围收在展开项中。单次运行另填未来的北京时间。非工作区范围在列表前显示范围说明，行内按需显示来源和有效期。

三段按钮在浅灰槽中等宽排列，顺序为“继承、关闭、开启”。选中的继承为白底深字，关闭为灰蓝底白字，开启为青绿底白字。每组以功能名称标注，忙碌或无写权限时禁用。缺失依赖以带下划线的名称呈现，点击后可定位相关功能。暂停操作独立于设置，按权限和范围出现。

### 草稿、预览与反馈

改动行显示浅绿底和“待保存”。底部深青色操作栏列出待保存数量、放弃修改和预览变更，预览按钮使用浅绿底。切换工作区、配置范围或离开当前页签前，存在未保存修改时提示确认。

原生对话框与标题关联，宽度至多 510px，高度至多为视窗的 90%。预览清单超过视窗高度的 33% 时独立滚动。清单上方标明范围、基准版本和修改数，下方填写变更原因。保存期间禁用提交与关闭。版本冲突显示“重新核对”，底栏同步切换为“核对修改”。重新读取后，只预览仍有差异的修改。成功反馈通过 `role="status"` 显示保存版本，有权限时可直接查看记录。

### 记录、工作区与账号

版本和成员角色均用紧凑矩形标记，内边距上下 3px、左右 9px。历史记录按条连续排列，版本、动作和范围在前，随后展示原因和设置值的变化，操作者和北京时间在后。还原对话框说明将创建新版本并保留暂停状态。工作区把基本信息与当前成员分区展示。账号页将修改密码集中在单列表单内，提交按钮明确提示成功后退出。

## Do's and Don'ts

### Do:

- **Do** 把“需先开启”及可定位的依赖名称放在功能说明下，用文字补足琥珀色提示。
- **Do** 用带名称的按钮组呈现“继承、关闭、开启”，按压状态与当前选择同步。
- **Do** 在预览中同时列出变更前后的生效状态和设置值，对连带影响标明“依赖变化”。
- **Do** 在版本冲突时保留开关草稿，提供“重新核对”，由维护者确认剩余差异。

### Don't:

- **Don't** 仅用圆点颜色区分“未开启”“已关闭”“待依赖”和“已暂停”。
- **Don't** 将暂停合并为三段按钮中的“关闭”，两者对已保存设置的影响不同。
- **Don't** 给每个功能或每条历史记录单独加投影，也不要在手机上删去状态文字。
- **Don't** 把预览写成保存成功，或把开关开启写成已获得执行授权。
