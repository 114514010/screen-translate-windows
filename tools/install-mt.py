"""装本地微型翻译模型（en→zh）。约 100MB，CPU 可跑，不需要显卡。"""

import sys


def main():
    try:
        import argostranslate.package as P
    except ImportError:
        print("先装库：python -m pip install argostranslate")
        return 2
    P.update_package_index()
    pkgs = [p for p in P.get_available_packages()
            if p.from_code == "en" and p.to_code == "zh"]
    if not pkgs:
        print("没有 en→zh 语言包")
        return 3
    P.install_from_path(pkgs[0].download())
    print("已安装 en->zh")
    return 0


if __name__ == "__main__":
    sys.exit(main())
