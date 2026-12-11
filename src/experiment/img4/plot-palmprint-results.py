"""Regenerate the Case 4 experiment figures from the recorded data."""

import json
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt
import seaborn as sns


FIGURES = Path(__file__).resolve().parent
REPO = FIGURES.parents[2]
OM_DIR = REPO / "samples/case4/models/om"
INVENTORY = OM_DIR / "ace1_nanodet_dual_board_manifest.json"
ACL_INVENTORY = OM_DIR / "case4_dualboard_minimal_cann8_inventory.json"
BLUE = "#275789"
ORANGE = "#A34A20"
INK = "#192D42"
GRID = "#D9E2EC"

# Historical measurements transcribed from samples/case4/docs/08-validation-and-results.md.
P50 = (
    ("PicoDet XS-320", 7.647, 6.206),
    ("PicoDet XS-416", 13.329, 11.341),
    ("NanoDet Plus-M15-416", 25.011, 16.523),
)
PICODET_AP = (
    ("M-416", 0.670389), ("L-320", 0.668991), ("S-416", 0.662873),
    ("XS-416", 0.660646), ("M-320", 0.656863), ("S-320", 0.652750),
    ("XS-320", 0.641164),
)
GATE = (
    ("EfficientNet-B0", 99.1645, 0.288, 1.276),
    ("LCNet-100", 99.1003, 0.000, 1.624),
    ("NanoDet ShuffleNetV2", 98.3290, 0.721, 2.436),
)
COMPNET = (
    ("Tongji 600", 96.645833, 2.0625), ("IITD 460", 94.250000, 3.114583),
    ("REST 358", 96.125000, 2.343859), ("XJTU Flash 200", 93.291667, 3.135417),
    ("XJTU Natural 200", 95.187500, 2.583333),
)
GATE_PAIRED = (
    ("EfficientNet-B0", 0.007891, 101.985, 105.196),
    ("LCNet-100", 0.028587, 54.037, 55.651),
    ("NanoDet ShuffleNetV2", 0.006211, 27.082, 27.640),
)
# The six models are in the same order in the verified 20T October reports.
TONGJI_20T = (
    ("CCNet", 20.625, 43.488924, 0.59578546, 41.280854, 45.50),
    ("Tongji 600", 99.50, 1.50, 0.99912959, 0.857595, 2.1875),
    ("IITD 460", 98.00, 2.50, 0.99754260, 3.953323, 1.8125),
    ("REST 358", 97.50, 2.00, 0.99863995, 2.388449, 1.6875),
    ("XJTU Flash 200", 98.25, 1.749604, 0.99793020, 1.517405, 1.75),
    ("XJTU Natural 200", 97.75, 1.50, 0.99903817, 1.234983, 1.8125),
)
POLYU_20T = (
    ("CCNet", 14.166667, 43.525185, 0.58563045),
    ("Tongji 600", 99.791667, 2.083333, 0.99835484),
    ("IITD 460", 99.791667, 1.354167, 0.99857736),
    ("REST 358", 99.375, 2.083333, 0.99850016),
    ("XJTU Flash 200", 99.375, 1.25, 0.99934342),
    ("XJTU Natural 200", 99.583333, 1.979826, 0.99837121),
)
ENCODER_20T = (
    ("CCNet", 34.407, 35.825, 35.316),
    ("Tongji 600", 3.420, 3.508, 4.735),
    ("IITD 460", 3.449, 3.487, 4.752),
    ("REST 358", 3.388, 3.437, 4.738),
    ("XJTU Flash 200", 3.400, 3.470, 4.725),
    ("XJTU Natural 200", 3.384, 3.434, 4.701),
)
COMPNET_SMOKE = (
    ("Tongji 600", 7.088, 4.204), ("IITD 460", 7.015, 4.145),
    ("REST 358", 6.980, 4.099), ("XJTU Flash 200", 6.958, 4.010),
    ("XJTU Natural 200", 7.236, 3.986),
)
NANODET_SINGLE = (
    ("8T · FP32", 0.243766, 0.023380), ("8T · 混合精度", 0.242814, 0.023412),
    ("20T · FP32", 0.243766, 0.023380), ("20T · 混合精度", 0.242814, 0.023412),
)
# Git 0ad167f, handed-seed43-fulltest-8t-20261115/fulltest-comparison.csv.
SEED43_AP = (
    ("CUDA ONNX", 0.6756978595610517, 0.9855979200456066, 0.8261999225478591),
    ("8T FP32", 0.5608038717270114, 0.9802433374806645, 0.5973126532733322),
    ("8T FP16", 0.5607993693575033, 0.9802623069336318, 0.5983470483988977),
    ("8T 混合精度", 0.5607993693575033, 0.9802623069336318, 0.5983470483988977),
)
NANODET_LABELS = (
    "Legacy EfficientLite0-320", "Legacy EfficientLite1-416", "Legacy EfficientLite2-512",
    "Legacy G-416", "Legacy M-320", "Legacy M-416", "Legacy M05-320",
    "Legacy M15-320", "Legacy M15-416", "Legacy RepVGG-A0-416",
    "Legacy Transformer-320", "Plus ConvNeXt-Nano-640", "Plus M-320",
    "Plus M-416", "Plus M15-320", "Plus M15-416",
)


def format_axis(ax, label):
    ax.set_xlabel(label, loc="right", color=INK, labelpad=7)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.spines[["left", "top", "right"]].set_visible(False)
    ax.spines["bottom"].set_color("#A2AEBA")
    ax.tick_params(axis="both", length=0, pad=7, colors=INK)
    ax.invert_yaxis()


def save(fig, name):
    for suffix in ("png", "pdf"):
        fig.savefig(FIGURES / f"{name}.{suffix}", dpi=180, facecolor="white")
    plt.close(fig)


def plot_latency(rows, title, subtitle, metric, extent, decimals, name):
    labels, eight, twenty = zip(*rows)
    y = range(len(labels))

    fig, ax = plt.subplots(figsize=(7.0, 2.4 + 0.25 * len(labels)))
    fig.subplots_adjust(left=0.34, right=0.97, bottom=0.23, top=0.70)
    fig.text(0.035, 0.90, title, fontsize=16, color=INK)
    fig.text(0.035, 0.79, subtitle, fontsize=10, color=INK)
    ax.hlines(y, twenty, eight, color="#9CAEC0", linewidth=2)
    ax.scatter(eight, y, marker="o", s=55, color=BLUE, label="8T", zorder=3)
    ax.scatter(twenty, y, marker="D", s=45, color=ORANGE, label="20T", zorder=3)
    ax.set_yticks(y, labels)
    for index, a, b in zip(y, eight, twenty):
        ax.annotate(f"{a:.{decimals}f}", (a, index), xytext=(6, 0), textcoords="offset points", va="center", fontsize=9, color=BLUE)
        ax.annotate(f"{b:.{decimals}f}", (b, index), xytext=(-6, 0), textcoords="offset points", va="center", ha="right", fontsize=9, color=ORANGE)
    ax.set_xlim(0, extent)
    ax.set_ylim(-0.5, len(labels) - 0.5)
    ax.legend(loc="lower right", bbox_to_anchor=(1, 1.07), frameon=False, ncols=2)
    format_axis(ax, metric)
    save(fig, name)


def format_nanodet_axis(ax, label):
    ax.set_xlabel(label, labelpad=9)
    ax.set_axisbelow(True)
    ax.tick_params(axis="both", length=0, pad=6)
    ax.set_ylim(ax.get_ylim()[::-1])
    sns.despine(ax=ax, left=True)


@sns.axes_style("whitegrid", {"font.family": ["Microsoft YaHei"]})
def plot_conversion_errors():
    labels = NANODET_LABELS
    artifacts = json.loads(INVENTORY.read_text(encoding="utf-8"))["artifacts"]
    by_model_and_board = {(item["model_id"], item["tier"]): item for item in artifacts}
    model_ids = ["nanodet-letterbox-" + name.lower().replace(" ", "-") for name in labels]
    if len(model_ids) * 2 != len(artifacts) or len(set(model_ids)) != len(model_ids):
        raise ValueError("The NanoDet table does not cover the inventory exactly")

    blue, orange = sns.color_palette("colorblind", 2)
    fig, ax = plt.subplots(figsize=(7.0, 5.55))
    fig.subplots_adjust(left=0.35, right=0.96, bottom=0.13, top=0.79)
    fig.text(0.035, 0.94, "NanoDet转换后的输出误差", fontsize=16, color=INK)
    fig.text(0.035, 0.885, "同一输入下比较ONNX与OM · 两块板均有16个模型超出容差", fontsize=10, color=INK)
    for tier, marker, color, offset in (
        ("8t", "o", blue, -0.18),
        ("20t", "D", orange, 0.18),
    ):
        series = [by_model_and_board[model_id, tier] for model_id in model_ids]
        if any(item["acl_status"] != "observed_fail_numerical" for item in series):
            raise ValueError("The conversion status has changed; review the figure caption")
        ax.scatter(
            [item["acl_max_abs_error"] for item in series],
            [index + offset for index in range(len(labels))],
            marker=marker, s=22, color=color, label=tier.upper(), zorder=3,
        )
        if tier == "8t":
            for index, item in enumerate(series):
                other = by_model_and_board[item["model_id"], "20t"]
                value = item["acl_max_abs_error"]
                if value != other["acl_max_abs_error"]:
                    raise ValueError("Board errors differ; label both observations")
                ax.annotate(f"{value:.5f}", (value, index), xytext=(7, 0),
                            textcoords="offset points", va="center", fontsize=8.5, color=INK)
    ax.set_yticks(range(len(labels)), labels)
    ax.set_xlim(0, 8.8)
    ax.set_ylim(-0.65, len(labels) - 0.35)
    ax.legend(loc="lower right", bbox_to_anchor=(1.0, 1.015), frameon=False, ncols=2)
    for tick in ax.get_yticklabels():
        if tick.get_text() in {"Legacy G-416", "Plus ConvNeXt-Nano-640"}:
            tick.set_fontweight("bold")
    format_nanodet_axis(ax, "相对 ONNX 输出的最大绝对误差")
    fig.text(0.035, 0.018, "Legacy G-416未出框；Plus ConvNeXt-Nano-640误差最大。", fontsize=9.5, color=INK)
    save(fig, "palmprint-nanodet-conversion-error")


def plot_metrics(rows, panels, title, subtitle, name, left=0.30, failed=()):
    labels = [row[0] for row in rows]
    y = range(len(labels))
    fig, axes = plt.subplots(1, len(panels), figsize=(7, 2.45 + 0.21 * len(labels)), squeeze=False)
    fig.subplots_adjust(left=left, right=0.96, bottom=0.18, top=0.67, wspace=0.34)
    fig.text(0.035, 0.91, title, fontsize=16, color=INK)
    fig.text(0.035, 0.80, subtitle, fontsize=10, color=INK)
    for index, (ax, (heading, limits, ticks, decimals)) in enumerate(zip(axes[0], panels)):
        values = [row[index + 1] for row in rows]
        ax.set_title(heading, loc="left", fontsize=10, color=INK, pad=7)
        rounding = Decimal(1).scaleb(-decimals)
        for value, row in zip(values, y):
            color = ORANGE if row in failed else BLUE
            marker = "x" if row in failed else "o"
            ax.scatter(value, row, s=29, marker=marker, color=color, zorder=3, clip_on=False)
            printed = Decimal(str(value)).quantize(rounding, rounding=ROUND_HALF_UP)
            near_right = value > limits[0] + 0.83 * (limits[1] - limits[0])
            ax.annotate(str(printed), (value, row), xytext=(-5 if near_right else 5, 0),
                        textcoords="offset points", ha="right" if near_right else "left",
                        va="center", fontsize=8.5, color=INK)
        ax.set_xlim(*limits)
        ax.set_xticks(ticks)
        ax.set_ylim(-0.5, len(labels) - 0.5)
        ax.set_yticks(y, labels if index == 0 else [""] * len(labels))
        format_axis(ax, "")
    save(fig, name)


@sns.axes_style("whitegrid", {"font.family": ["Microsoft YaHei"]})
def plot_nanodet_ap():
    blue, orange = sns.color_palette("colorblind", 2)
    fig, ax = plt.subplots(figsize=(7, 2.8))
    fig.subplots_adjust(left=0.29, right=0.96, bottom=0.22, top=0.68)
    fig.text(0.035, 0.90, "NanoDet转换前后的双类别检测AP", fontsize=16, color=INK)
    fig.text(0.035, 0.79, "历史双类别测试 · 8T和20T的OM AP分别保留", fontsize=10, color=INK)
    ax.scatter([0.681661], [0], marker="s", s=40, color=INK, label="ONNX", zorder=3)
    for offset, color, marker, label in ((-0.13, blue, "o", "8T OM"), (0.13, orange, "D", "20T OM")):
        ax.scatter([0.582934, 0.340921], [offset, 1 + offset],
                   marker=marker, s=36, color=color, label=label, zorder=3)
    for row, value in ((0, 0.582934), (1, 0.340921)):
        ax.annotate(f"{value:.6f}", (value, row), xytext=(-8, 0), textcoords="offset points",
                    va="center", ha="right", fontsize=9, color=INK)
    ax.annotate("0.681661", (0.681661, 0), xytext=(7, 0), textcoords="offset points",
                va="center", fontsize=9, color=INK)
    ax.text(0.46, 1, "ONNX AP未单列", va="center", fontsize=9, color="#4E5E70")
    ax.set_yticks([0, 1], ["Plus-M15-416", "Legacy-G-416"])
    ax.set_xlim(0, 0.83)
    ax.set_ylim(-0.55, 1.55)
    ax.legend(loc="lower right", bbox_to_anchor=(1, 1.01), ncols=3, frameon=False)
    format_nanodet_axis(ax, "COCO 边框 AP")
    save(fig, "palmprint-nanodet-ap")


def main():
    records = json.loads(ACL_INVENTORY.read_text(encoding="utf-8"))["artifacts"]
    acl = {(item["model_id"], item["tier"]): item["acl_execute_ms"] for item in records}
    models = (("PicoDet-M416", "picodet-letterbox-picodet-m-416"),
              ("EfficientNet-B0", "palm-reject-efficientnet-b0"), ("CCNet", "ccnet"))
    acl_rows = [(label, acl[model, "8t"], acl[model, "20t"]) for label, model in models]
    with plt.rc_context({"font.family": "Microsoft YaHei", "font.size": 10, "pdf.fonttype": 42}):
        plot_latency(P50, "同一模型在8T与20T上的检测耗时", "历史双类别检测记录 · 同一模型板间配对",
                     "P50（毫秒）", 30, 3, "palmprint-detector-board-latency")
        plot_latency(acl_rows, "课堂模型的双板单次试运行", "CANN 8.0.0 · ACL执行、同步和输出回传",
                     "单次耗时（毫秒）", 50, 2, "palmprint-acl-smoke-latency")
        plot_latency(COMPNET_SMOKE, "五个CompNet模型的单次耗时", "12月5日 · 每个模型在两块板上各执行一次",
                     "单次耗时（毫秒）", 8.5, 3, "palmprint-compnet-board-smoke")
        plot_metrics(PICODET_AP, [("COCO边框AP", (0.63, 0.683), [0.63, 0.64, 0.65, 0.66, 0.67, 0.68], 4)],
                     "PicoDet单类别检测质量", "20T历史测试 · 1542张图像、1543个标注框",
                     "palmprint-picodet-single-class-ap", left=0.20)
        plot_nanodet_ap()
        plot_conversion_errors()
        plot_metrics(NANODET_SINGLE, [
            ("最大绝对误差", (0.238, 0.2465), [0.238, 0.242, 0.246], 6),
            ("平均绝对误差", (0.02320, 0.02357), [0.0232, 0.0233, 0.0234, 0.0235], 6),
        ], "NanoDet-Plus-M320原始张量对照", "四组结果均超出容差 · 横轴放大以显示差异",
                     "palmprint-nanodet-single-class-error", left=0.23)
        plot_metrics(SEED43_AP, [
            ("AP50–95", (0.5, 1.0), [0.5, 0.7, 0.9], 4),
            ("AP50", (0.5, 1.0), [0.5, 0.7, 0.9], 4),
            ("AP75", (0.5, 1.0), [0.5, 0.7, 0.9], 4),
        ], "左右掌NanoDet转换后的框定位质量", "直接缩放输入 · 1600张图像 · 三图使用同一AP刻度",
                     "palmprint-nanodet-box-accuracy", left=0.20)
        plot_metrics(GATE, [
            ("准确率（%）", (98, 99.9), [98, 99], 2),
            ("掌心误拒率（%）", (0, 1.07), [0, 0.5, 1], 2),
            ("拒绝类误接受率（%）", (0, 3.15), [0, 1, 2, 3], 2),
        ], "掌心分类器的准确率和错误率", "20T历史测试 · 694张掌心ROI、862张拒绝类ROI",
                     "palmprint-palm-gate-metrics", left=0.32)
        plot_metrics(GATE_PAIRED, [
            ("最大概率差", (0, 0.034), [0, 0.01, 0.02, 0.03], 6),
            ("OM平均耗时（ms）", (0, 120), [0, 50, 100], 2),
            ("OM P95（ms）", (0, 120), [0, 50, 100], 2),
        ], "掌心分类器的转换误差与耗时", "20T同图配对 · 耗时含单张ROI推理及输入输出拷贝",
                     "palmprint-palm-gate-conversion-latency", left=0.30)
        plot_metrics(COMPNET, [
            ("闭集Rank-1（%）", (92, 99), [92, 94, 96, 98], 2),
            ("一对一EER（%）", (1.8, 3.65), [2, 2.5, 3, 3.5], 2),
        ], "五个CompNet权重在Tongji数据集上的表现", "8T历史测试 · 测试集包含480个掌身份",
                     "palmprint-compnet-tongji-metrics", left=0.27)
        identity_panels = [
            ("闭集Rank-1（%）", (0, 103), [0, 50, 100], 2),
            ("一对一EER（%）", (0, 50), [0, 20, 40], 2),
            ("一对一AUC", (0.5, 1.012), [0.5, 0.75, 1.0], 4),
        ]
        plot_metrics(TONGJI_20T, identity_panels, "20T历史子集的Tongji识别结果",
                     "20个身份用于校准 · 80个身份用于测试 · 800次查询",
                     "palmprint-tongji-20t-subset", left=0.25)
        threshold_rows = [(label, far, frr) for label, _, _, _, far, frr in TONGJI_20T]
        plot_metrics(threshold_rows, [
            ("误接受率FAR（%）", (0, 50), [0, 20, 40], 2),
            ("误拒率FRR（%）", (0, 50), [0, 20, 40], 2),
        ], "按校准阈值判定的Tongji验证错误", "20T历史子集 · 在独立测试身份上统计",
                     "palmprint-tongji-20t-threshold-errors", left=0.25)
        plot_metrics(POLYU_20T, identity_panels, "20T历史PolyU-B评测与退出状态",
                     "480次查询 · 圆点：正常退出 · 叉号：写出指标后异常退出（139）",
                     "palmprint-polyu-20t-exit-state", left=0.25, failed=(0, 1, 3, 4, 5))
        plot_metrics(ENCODER_20T, [
            ("模型P50（ms）", (0, 40), [0, 15, 30], 3),
            ("模型P95（ms）", (0, 40), [0, 15, 30], 3),
            ("ROI编码P50（ms）", (0, 40), [0, 15, 30], 3),
        ], "CCNet与CompNet的20T历史耗时", "固定ROI · 预热10次 · 每轮100次，共3轮",
                     "palmprint-encoder-20t-latency", left=0.25)


if __name__ == "__main__":
    main()
