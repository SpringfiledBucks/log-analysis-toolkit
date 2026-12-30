import argparse
from pathlib import Path

from .analysis import analyze
from .config import load_config
from .export import export


def run(config, output, *, synthetic=False):
    sources = load_config(config)[-1]
    report = analyze(config, synthetic=synthetic)
    export(report, output, {config.resolve(), *(s[0] for s in sources)})
    return report


def main():
    parser = argparse.ArgumentParser(description="离线多源日志分析")
    parser.add_argument("config", type=Path, help="JSON 配置文件")
    parser.add_argument("-o", "--output", type=Path, default=Path("output/report"))
    args = parser.parse_args()
    try:
        report = run(args.config, args.output)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    s = report["summary"]
    print(f"有效入口 {s['requests']} | 5xx {s['errors']} | 待核与排除 {s['reviews']}")
    print((args.output / "report.html").resolve())
    if not s["requests"] or any(q["problem"] or not q["valid"] for q in report["sources"]):
        print("来源缺失、不可读、为空或无有效入口，请查阅数据质量。")
        return 1
    return 0
