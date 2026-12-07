"""从逐图 JSON 生成可逐项复核的研究结果表。"""

import argparse
import json
from pathlib import Path
from statistics import mean


def comparison(counts):
    """返回交并比及黄、褐面积占比的绝对误差，面积单位为百分点。"""
    ref, pred = counts["ref"], counts["pred"]
    errors = [
        abs(100 * ref[i] / sum(ref[1:]) - 100 * pred[i] / sum(pred[1:])) for i in (2, 3)
    ]
    return counts["intersection"] / counts["union"], *errors


def summarize(data):
    """生成受控场景、实拍网格与时序规则三组试验表格。"""
    out = [
        "# 家庭绿植监测对照实验结果",
        "",
        "## 受控场景",
        "",
        "6 张已知像素真值的图像，共用叶面，改变背景及亮度。分数极差为同一方法六张图的最高分减最低分。",
        "",
        "|方法|背景|平均像素 IoU|黄化占比平均绝对误差（百分点）|褐变占比平均绝对误差（百分点）|",
        "|---|---|---:|---:|---:|",
    ]
    for method in ("HSV", "GrabCut"):
        for bg in ("灰底", "黄底"):
            items = [
                comparison(row["counts"][method])
                for row in data["controlled"]
                if row["background"] == bg
            ]
            out.append(
                f"|{method}|{bg}|"
                + "|".join(f"{mean(col):.3f}" for col in zip(*items))
                + "|"
            )
    out.extend(["", "|方法|六种条件最低分|最高分|极差|", "|---|---:|---:|---:|"])
    for method in ("HSV", "GrabCut"):
        scores = [row["scores"][method] for row in data["controlled"]]
        out.append(
            f"|{method}|{min(scores):.2f}|{max(scores):.2f}|{max(scores) - min(scores):.2f}|"
        )

    rows = [r for group in data["plants"].values() for r in group]
    out.extend(
        [
            "",
            "## 实拍分割",
            "",
            "以下为 4 张照片的稀疏网格中心点。合并混淆计数再计算指标，每点等权。误差分母分别为该方法预测前景点数与参考前景点数。",
            "",
            "|方法|可判读点|参考前景点|预测前景点|交集 / 并集|点集 IoU|黄化占比绝对误差（百分点）|褐变占比绝对误差（百分点）|",
            "|---|---:|---:|---:|---|---:|---:|---:|",
        ]
    )
    for method in ("HSV", "GrabCut"):
        grids = [r["grid"][method] for r in rows if "grid" in r]
        total = {k: sum(g[k] for g in grids) for k in ("intersection", "union")}
        for key in ("ref", "pred"):
            total[key] = list(map(sum, zip(*(g[key] for g in grids))))
        iou, ye, be = comparison(total)
        out.append(
            f"|{method}|{sum(total['ref'])}|{sum(total['ref'][1:])}|{sum(total['pred'][1:])}|{total['intersection']} / {total['union']}|{iou:.3f}|{ye:.2f}|{be:.2f}|"
        )
    out.extend(
        [
            "",
            "这些参考点没有明确的黄叶或褐叶阳性点，只能揭示背景误收等偏差。分割正确识别黄褐叶面的能力仍需实拍阳性标注。",
            "",
            "|样本组|张数|两方法黄化占比平均绝对差（百分点）|褐变占比平均绝对差（百分点）|黄化分歧最大样例|",
            "|---|---:|---:|---:|---|",
        ]
    )
    for plant, group in data["plants"].items():

        def diff(row, key):
            """比较两方法对同一原图的面积占比估计。"""
            m = row["metrics"]
            return abs(m["HSV"][key] - m["GrabCut"][key])

        worst = max(group, key=lambda r: diff(r, "yellow"))
        out.append(
            f"|{plant}|{len(group)}|{mean(diff(r, 'yellow') for r in group):.2f}|{mean(diff(r, 'brown') for r in group):.2f}|{worst['file']}（{diff(worst, 'yellow'):.2f} 个百分点）|"
        )

    out.extend(
        [
            "",
            "## 实拍时序",
            "",
            "“提示”按逐次观测计数，包括关注和严重。同一事件可以持续多个观测日。主回放剔除归属存疑的绿萝 10.26，保留文件名时间间隔。",
            "",
            "|植物|评分观测|仅绝对分提示|加入时序后提示|仅时序新增的日期（月.日）|",
            "|---|---:|---:|---:|---|",
        ]
    )
    for plant, group in data["plants"].items():
        valid = [r for r in group if r["primary"]["status"] == "评分"]
        added = [
            Path(r["file"]).stem
            for r in valid
            if r["primary"]["absolute"] != r["primary"]["temporal"]
        ]
        a, b = [
            sum(r["primary"][k] != "正常" for r in valid)
            for k in ("absolute", "temporal")
        ]
        out.append(f"|{plant}|{len(valid)}|{a}|{b}|{'、'.join(added) or '无'}|")
    pothos = data["plants"]["绿萝"]
    changed = [
        r["day"]
        for r in pothos
        if not r["suspect"] and r["primary"] != r["sensitivity"]
    ]
    suspect = next(r for r in pothos if r["suspect"])["sensitivity"]
    out.extend(
        [
            "",
            f"敏感性复算纳入绿萝 10.26 后，该日结果为 {suspect['score']} 分、{suspect['temporal']}。其他日期的评分、等级或趋势文本变化涉及 {len(changed)} 个日期"
            + ("（" + "、".join(changed) + "）" if changed else "")
            + "。",
            "",
            "![两株实拍评分与时序新增提示](实拍时序对照.svg)",
            "",
            "## 解读与边界",
            "",
            "薄荷 10.21 的 48 个网格点中只有 1 个被标为目标枝叶。两种方法都保留了该点，固定阈值额外收进 8 个背景点，默认框 GrabCut 额外收进 20 个。绿萝 10.1 在 45 个可判读点中有 11 个目标枝叶点，GrabCut 对这 45 点全部判对。两例说明取景差异足以改变方法排名。",
            "",
            "固定颜色阈值可能把偏黄的背景计入叶面；GrabCut 也会受取景和背景边缘影响。可对照[薄荷 10.1 基线覆盖图](../基线分割对照.jpg)中误收的台面。受控图的颜色与轮廓较简单；两株实拍的取景、光照均发生变化，不能据此给出跨家庭或跨品种性能保证。",
            "",
            "时序分歧表示连续下降规则改变了提示等级。真实病变起点、恢复时间及稳定期缺少同期记录，因此本实验只报告规则行为。详见同目录实验方案、归一化网格标注、输入清单与逐图结果。",
            "",
            "## 复现",
            "",
            "在项目根目录执行；原图留在本地资料目录。",
            "",
            "```sh",
            'PYTHONPATH=. .venv/bin/python docs/validation/阶段三/replay.py "/Users/cixu/Downloads/绿植" --out /tmp/plant-phase3.json',
            "cmp /tmp/plant-phase3.json docs/validation/阶段三/结果.json",
            ".venv/bin/python docs/validation/阶段三/summarize.py /tmp/plant-phase3.json",
            "```",
            "",
            "计算版本："
            + "，".join(f"{k} {v}" for k, v in data["versions"].items())
            + "。",
        ]
    )
    return "\n".join(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    args = parser.parse_args()
    print(summarize(json.loads(args.results.read_text())))
