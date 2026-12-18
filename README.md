# DFT-AutoFlow

**VASP 跑完了，可以接着算态密度吗？** 这个中文 Codex Skill 帮你把调度状态、电子收敛、末步受力和结构证据放到一起检查，再决定下一步。

![从调度状态到结构复核的检查流程](flow.svg)

## 1. 安装

**只想让 Codex 帮忙检查计算**，按方式 A 安装。**要在超算上自动接力**，按方式 B 在集群安装。两种方式可以独立使用。

### 方式 A · 在 Codex 中安装

复制下面这句话发给 Codex。

> 请从 https://github.com/cwz-123/DFT-AutoFlow 安装 skills/vasp-workflow 到我的个人技能目录 ~/.agents/skills/vasp-workflow，保留 scripts、references 和 agents 子目录。安装后检查 SKILL.md 是否存在，不要提交计算。

重新打开 Codex，在项目目录开启新会话，输入下方示例。如果技能没有出现，检查个人技能目录下是否存在 vasp-workflow/SKILL.md，避免多套一层文件夹。

### 方式 B · 在 Linux 集群安装

需要 Git 和 Python 3.10 或更高版本。检查与调度脚本只用 Python 标准库，无需安装额外 Python 包。以下命令在 Bash 中运行。

~~~bash
cd "$HOME"
git clone https://github.com/cwz-123/DFT-AutoFlow.git
cd DFT-AutoFlow
python3 --version
python3 -m unittest -v
python3 skills/vasp-workflow/scripts/relay.py --help
~~~

测试结束出现 OK，且最后一条命令显示帮助信息，说明脚本可以加载。离线测试不消耗核时。实际计算需另备 VASP、授权赝势和可用的 Slurm 账户。

如果集群不能访问 GitHub，可从仓库首页选择 Code → Download ZIP，上传到集群并解压为 ~/DFT-AutoFlow，再进入该目录运行测试。

## 2. 使用 Codex 检查作业

**检查现有弛豫** · 在含有 relax 目录的项目中发送以下指令。

> 用 $vasp-workflow 检查 relax 目录的 OUTCAR 和 CONTCAR，力目标为 0.01 eV/Å。列出最近五步最大力、受力最大的原子和还缺哪些验收证据。只读检查，不提交作业。

**准备下一轮计算** · 已有集群访问权限时，可以这样描述计算范围。

> 用 $vasp-workflow 准备固定晶格弛豫和静态 DOS 两项任务。每次 32 核、2 小时，每 30 分钟检查一次，每项最多重试一次，总预算 256 核时。请先检查模板和计划，只运行预检。

## 3. 不使用 Codex，直接检查文件

在仓库根目录运行。第一行用合成数据离线测试，后两行需要自己的计算文件。请将示例调度参数替换为实际记录。

~~~bash
python3 -m unittest -v
python3 skills/vasp-workflow/scripts/audit.py hash ./relax
python3 skills/vasp-workflow/scripts/audit.py relax ./relax --state COMPLETED --exit-code 0:0 --force 0.01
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

## 4. 启动自动监控与接力（v0.2）

[调度脚本](skills/vasp-workflow/scripts/relay.py) · [示例计划](skills/vasp-workflow/scripts/plan.example.json) · [模拟测试](test_relay.py)

在允许常驻进程的 Linux Slurm 主机上使用 Python 3.10+。本地可先预检。脚本调用当前用户的 sbatch、squeue、sacct 和 scontrol，无需提供 SSH 密码。请在独立私有项目目录运行，确认站点支持 flock、挂起作业及记账。不要把实际计算放入公开仓库。

### 准备独立的工作目录

以下示例在新目录中创建计划，已有同名项目时请换用新目录。先在集群上确认 Slurm 命令可用。

~~~bash
command -v sbatch squeue sacct scontrol
scripts="$HOME/DFT-AutoFlow/skills/vasp-workflow/scripts"
mkdir -m 700 "$HOME/vasp-demo" && cd "$HOME/vasp-demo" && mkdir relax dos && cp "$scripts/plan.example.json" plan.json
~~~

将自己的输入文件放进下列目录。两个 POSCAR 都需要提供，预检会核对元素和数量。示例中第二项使用第一项通过检查后的 CONTCAR 作为实际计算的 POSCAR。

~~~text
vasp-demo/
├── plan.json
├── relax/    INCAR  POSCAR  POTCAR  KPOINTS  run.sh
└── dos/      INCAR  POSCAR  POTCAR  KPOINTS  run.sh
~~~

打开 plan.json 按需修改。interval 用秒，minutes 用分钟，budget 用核时，force 用 eV/Å。示例配置如下。

~~~json
{
  "cores": 32, "minutes": 120, "budget": 256,
  "interval": 1800, "retries": 1,
  "tasks": [
    {"dir": "relax", "kind": "relax", "force": 0.01},
    {"dir": "dos", "kind": "static", "inherit": true}
  ]
}
~~~

1. 检查提交脚本。run.sh 使用 Linux 换行，在当前目录启动 VASP 并传递退出码。自行配置模块与分区。不要切换工作目录、修改输入、申请数组或在脚本中重复指定资源。
2. 调整计划。示例单节点 32 核，每次最多 120 分钟，轮询间隔 1800 秒，每项最多重试一次。预算 256 核时按本计划每次提交的完整时限累计，含失败重试，不抵扣提前结束的时间。其他项目用量、磁盘和账户余额须另查。
3. 检查 relax 的 EDIFFG 与计划一致，例如 -0.01 对应 force 为 0.01。dos 的 NSW 设为 0。

### 先预检，再启动

~~~bash
cd "$HOME/vasp-demo"
tool="$HOME/DFT-AutoFlow/skills/vasp-workflow/scripts/relay.py"
python3 "$tool" plan.json
~~~

确认预检通过、预算和队列设置正确后再执行下面一条。**带 --apply 的命令可能立即提交作业并消耗核时。**

~~~bash
python3 -u "$tool" plan.json --apply >> relay.log 2>&1
~~~

只想执行一轮时，用 python3 "$tool" plan.json --apply --once 替代上述常驻命令。两个模式不要同时启动。

### 查看进度、暂停与恢复

在另一个终端进入同一项目目录。日志显示轮询信息，状态文件记录每次尝试和作业号。

~~~bash
cd "$HOME/vasp-demo"
tail -n 30 relay.log
cat flow-state.json
squeue --me
~~~

需要暂停时执行命令：

~~~bash
touch PAUSE
~~~

确认旧监控进程已退出后，执行以下命令恢复。先核对当前队列，若有提交状态不明的作业，按下表排查。

~~~bash
cd "$HOME/vasp-demo"
mv PAUSE PAUSE.previous
python3 -u "$HOME/DFT-AutoFlow/skills/vasp-workflow/scripts/relay.py" plan.json --apply >> relay.log 2>&1
~~~

暂停在下一轮生效，不取消已提交作业。前台进程随终端退出，长期运行请按站点规定使用持久会话。检查 relay.log 与 flow-state.json，原目录 runs/0001 等保留。禁止删除状态后重新提交。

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

## 参与改进

欢迎提交脱敏的最小复现片段、VASP 版本和期望判断。请勿上传账号、密钥、授权文件、POTCAR 或未公开研究数据。

[MIT 许可证](LICENSE)
