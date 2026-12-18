## v0.2 · 直接运行监控与接力

[调度脚本](relay.py) · [示例计划](plan.example.json)

在允许常驻进程的 Linux Slurm 主机上使用 Python 3.10+。本地可先预检。脚本调用当前用户的 sbatch、squeue、sacct 和 scontrol，无需提供 SSH 密码。请在独立私有项目目录运行，确认站点支持 flock、挂起作业及记账。不要把实际计算放入公开仓库。

1. 复制示例到项目目录，命名为 plan.json。在同级准备 relax 和 dos 两个模板目录，各放 INCAR、POSCAR、KPOINTS、POTCAR、run.sh。run.sh 使用 Linux 换行，在当前目录启动 VASP 并传递退出码。自行配置模块与分区。不要切换工作目录、修改输入、申请数组或在脚本中重复指定资源。
2. 调整计划。示例单节点 32 核，每次最多 120 分钟，轮询间隔 1800 秒，每项最多重试一次。预算 256 核时按本计划每次提交的完整时限累计，含失败重试，不抵扣提前结束的时间。其他项目用量、磁盘和账户余额须另查。
3. 在本脚本所在目录设置变量后运行。下面的 /path/to/project 换成实际项目路径。

~~~bash
tool="$PWD/relay.py"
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

