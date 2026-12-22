# 资源说明

本项目修改了 [Free-swallow1/dsh-onmyoji-guide 的 characters.json](https://github.com/Free-swallow1/dsh-onmyoji-guide/blob/9ec39e80358495aeb126e8bd2d19c65e43ae1e7b/data/characters.json)。原始内容来自[阴阳师灰机 wiki](https://yys.huijiwiki.com/) 的贡献者，由 yys-bot 进行结构化整理。本项目仅保留 277 个式神的 ID、名字和稀有度，将 ID 转为文本，按名字索引。根据录像另补「刻世命」「笼梦祸津神」两个本地 ID。[核对来源和版本](https://github.com/Skylength/yys-iMaster/blob/main/docs/TECHNICAL_DESIGN.md#21-先用现成资料)。

`roster.json` 继续使用[署名-非商业性使用-相同方式共享 3.0 未本地化许可](https://creativecommons.org/licenses/by-nc-sa/3.0/deed.zh)，请保留署名、修改说明及[上游数据许可](https://github.com/Free-swallow1/dsh-onmyoji-guide/blob/9ec39e80358495aeb126e8bd2d19c65e43ae1e7b/LICENSE-DATA)。

`ocr_map.json` 为根据本地名牌识别结果核对的整名纠错规则。`signals.json` 为识别界面标志所用的区域位置和降采样数值特征。程序不附游戏录像、皮肤包或头像库。游戏相关权利归原权利人所有。

## 机制增强分析

仅在需要新分析时下载固定版本的社区数据，校验后存入用户本地缓存。技能原文及游戏素材的权利归原权利人。个人库可能含引用片段和私人复盘证据，请勿随代码分发。

- 式神、技能、御魂和通用机制参考 [dsh-onmyoji-guide 的数据目录](https://github.com/Free-swallow1/dsh-onmyoji-guide/tree/9ec39e80358495aeb126e8bd2d19c65e43ae1e7b/data)，来源及许可见上文。项目按阵容筛选，提取描述、消耗、升级和印记，改写通用规则，省略人物介绍及图像。
- 缺少的「刻世命」「笼梦祸津神」技能由 [Siterow/onmyoji-roster](https://github.com/Siterow/onmyoji-roster/blob/ca26da15d7bd4c3e15db01acee65ed786a320c70/data/scraped.json) 的灰机 Wiki 整理资料补充。
- 行动条判读参考 [onmyoji-guessing-sim 的时间轴实现](https://github.com/sdsdsssssdsd/onmyoji-guessing-sim/blob/1b7cd5603960ffb31b2140c5efb252b1778a70e4/battle-lab/kernel/timeline.ts)。程序只向模型说明适用条件，未引入模拟器代码或推定真实账号速度。
