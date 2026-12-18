# DFT-AutoFlow

**VASP 跑完了，可以接着算态密度吗？** 这个中文 Codex Skill 帮你把调度状态、电子收敛、末步受力和结构证据放到一起检查，再决定下一步。

![从调度状态到结构复核的检查流程](flow.svg)

## 三分钟上手

将下面一句话发给 Codex，安装后在新会话中调用。

> 请从 https://github.com/cwz-123/DFT-AutoFlow 安装 skills/vasp-workflow，保留完整目录。

也可以把本仓库的 [vasp-workflow](skills/vasp-workflow) 文件夹复制到个人技能目录 ~/.agents/skills/ 下。检查脚本只需 Python 3.10+ 标准库。实际计算需自备 VASP 授权、赝势和计算资源。

**第一次使用，先做只读检查**

> 用 $vasp-workflow 检查 relax 目录。力目标 0.01 eV/Å，告诉我最近五步最大力、受力最大的原子和还缺什么证据。暂不提交。

**需要接力时，写清预算**

> 用 $vasp-workflow 规划有序 Li₆PS₅Cl 体相弛豫、静态自洽和 DOS。总预算 200 核时，每次最多 56 核、2 小时，同类故障最多试一次。先给我看计划。

## 可直接运行的检查

在仓库根目录运行。第一行用合成数据离线测试，后两行需要自己的计算文件。请将示例调度参数替换为实际记录。

~~~bash
python -m unittest -v
python skills/vasp-workflow/scripts/audit.py hash ./relax
python skills/vasp-workflow/scripts/audit.py relax ./relax --state COMPLETED --exit-code 0:0 --force 0.01
~~~

|输出|含义|下一步|
|---|---|---|
|WAIT|还在运行或排队|只监控|
|REVIEW|调度或输出证据不足，或力未达标|检查 issues 或 reason|
|CHECK_STRUCTURE|常规弛豫初筛通过|对照 XML、CONTCAR 与结构约束|

例如末步最大力 0.032 eV/Å，目标 0.01 eV/Å，即使退出码是 0:0，仍返回 REVIEW。脚本按每个原子三维力的模取最大值，原子序号从 1 开始。初筛通过退出 0，等待或复核退出 1，输入错误退出 2。

## 计算路线

~~~mermaid
flowchart LR
 A[体相弛豫] --> B[静态自洽]
 B --> C[能带 / DOS / 电荷]
 A --> D[缺陷构型]
 D --> E[局部电子态]
 D --> F[端点与 NEB]
 A --> G[弹性与稳定性]
 G --> H[热学估算]
 F --> I[迁移构型标注]
 J[热轨迹与应变采样] --> I
 I --> K[机器学习势验证]
~~~

- [Slurm 接力手册](skills/vasp-workflow/references/slurm.md) · 挂起提交、唯一登记、核时预算、故障分流。
- [物性检查表](skills/vasp-workflow/references/materials.md) · 从 104 原子体相到缺陷、弹性和迁移。
- [Skill 主入口](skills/vasp-workflow/SKILL.md) · 每轮判断和汇报方式。

## v0.2 · 直接运行监控与接力

[调度脚本](skills/vasp-workflow/scripts/relay.py) · [示例计划](skills/vasp-workflow/scripts/plan.example.json) · [模拟测试](test_relay.py)

在允许常驻进程的 Linux Slurm 主机上使用 Python 3.10+。本地可先预检。脚本调用当前用户的 sbatch、squeue、sacct 和 scontrol，无需提供 SSH 密码。请在独立私有项目目录运行，确认站点支持 flock、挂起作业及记账。不要把实际计算放入公开仓库。

1. 复制示例到项目目录，命名为 plan.json。在同级准备 relax 和 dos 两个模板目录，各放 INCAR、POSCAR、KPOINTS、POTCAR、run.sh。run.sh 使用 Linux 换行，在当前目录启动 VASP 并传递退出码。自行配置模块与分区。不要切换工作目录、修改输入、申请数组或在脚本中重复指定资源。
2. 调整计划。示例单节点 32 核，每次最多 120 分钟，轮询间隔 1800 秒，每项最多重试一次。预算 256 核时按本计划每次提交的完整时限累计，含失败重试，不抵扣提前结束的时间。其他项目用量、磁盘和账户余额须另查。
3. 在仓库根目录设置变量后运行。下面的 /path/to/project 换成实际项目路径。

~~~bash
tool="$PWD/skills/vasp-workflow/scripts/relay.py"
cd /path/to/project
python3 "$tool" plan.json                     # 只预检
python3 "$tool" plan.json --apply --once      # 可选，执行一轮，可能实际提交
python3 -u "$tool" plan.json --apply >> relay.log 2>&1
~~~

**暂停** 在计划目录创建空文件 PAUSE，下一轮停止，不取消已提交作业。移走该标记后重新执行相同命令。前台进程随终端退出，长期运行请按站点规定使用持久会话。检查 relay.log 与 flow-state.json，原目录 runs/0001 等保留。禁止删除状态后重新提交。

|条件|执行动作|
|---|---|
|新任务|独立复制五个输入，挂起提交，记录 ID，核对目录、时限、核数及哈希后释放|
|队列中或记账暂缺|等待，下轮再查|
|固定胞弛豫通过|检查力、电子步、末帧坐标和晶格，同一轮启动下一项。inherit 为 true 时继承上一弛豫的 CONTCAR|
|NODE_FAIL|新目录按原输入重试|
|TIMEOUT 或耗尽 NSW|仅弛豫且完整帧与末态一致等检查通过时，用 CONTCAR 续算|
|电子步触顶且缺收敛标志|新目录从原结构重算，NELM 加倍，最高 160。保持原收敛精度|
|异常、超预算或重试耗尽|停止并输出原因。提交回执不明或仍挂起时人工核对作业号，避免重复计费|

**适用范围** 仅串行新计划，常规自洽固定胞弛豫（ISIF=2，IBRION=1 或 2，负 EDIFFG 与 force 相符）和静态自洽（NSW=0）。POSCAR 含元素行，比例为 1，Direct 坐标，无选择性固定。INCAR 每行一个参数，默认从头计算。自动流程需要 OUTCAR 和 vasprun.xml，弛豫还需 CONTCAR。静态结束只表示自洽检查通过，DOSCAR、物性及结构支路另行验收。NEB、变胞、带电缺陷等按手册单独处理。使用合成数据和模拟调度器验证，尚未在实际集群端到端测试。

## 设计参考

阅读了以下项目的对应版本，按材料计算中的验收需求独立编写脚本。

|项目与版本|借鉴思路|本项目的处理|
|---|---|---|
|[DFT_Skills](https://github.com/FonaTech/DFT_Skills/tree/4e83be8d4aacf6285ef5b223df43c5adb6fd1f6f) · MIT|目录和队列联合监控|分开报告调度终态和结构复核|
|[dft-autopilot-mcp](https://github.com/The66user/dft-autopilot-mcp/tree/8a2e59cbebf117fbd4d2e9e4182a227c72e74eb3) · Apache-2.0|SSH 与 Slurm 状态查询|保留已有集群环境，按作业号和目录核对|
|[Deep-Matter-Chem-Skills](https://github.com/SFETNI/Deep-Matter-Chem-Skills/tree/10b807d34f423646df05325fa3f3fda5eb1f4d58) · MIT|高通量依赖管理与超时恢复|增加重试上限与物性验收条件|

## 参与改进

欢迎提交脱敏的最小复现片段、VASP 版本和期望判断。请勿上传账号、密钥、授权文件、POTCAR 或未公开研究数据。

[MIT 许可证](LICENSE)
