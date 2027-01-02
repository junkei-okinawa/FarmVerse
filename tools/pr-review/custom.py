"""このリポジトリのルール。ほかのリポジトリにコピーしたら、直すのはこのファイルだけ。

review.py が、このディレクトリが develop と同じことを確かめたあとで読み込む。
"""

import fnmatch
import re
from pathlib import Path

# ─── レビューの基準 (PR のマージ先の版を読む) ─────────────────────────────
BASES = ("develop", "staging", "main")  # 保護されたブランチだけ。ほかはルールを差し替えられる
RULE_FILES = ["CLAUDE.md", "docs/PRODUCT.md", "docs/DESIGN.md", "docs/SECURITY.md", "docs/RELEASE.md"]
CRITERIA = """- must: 安全の大原則の違反 (火災・感電・けが・機器の破損につながる道)、不具合、秘密情報の問題、データを失う変更、PR が直すと言うことが直っていない
- recommend: 原則 (P・D) に理由なく外れる、壊れても気づけない、テストがない、動きが分かりにくい
- nits: それ以外の小さな点

指摘の出し方:
- これは個人が自宅で使う仕組みです。業者向けや製品向けの基準は求めません。
- must と recommend は、この PR を入れると現実に起きそうな問題で、直す手間に見合うものだけにします。
- 理屈の上でありえるだけのこと、念のための注意の追加、理想の手順、言い回しや日付の書き分けは、出さないでください。
- 文書の PR で、注意事項や条件を増やすよう求めないでください。誤り、食い違い、現実に危険な記述は指摘します。
- 書いた側が直さない理由を返信し、常識的に納得できるなら resolved にします。
- ただし、この PR の変更で生じる、火災・感電・けがにつながる道と秘密情報の漏れは、起きにくくても出します。
- 指摘は 0 件でかまいません。数を出す必要はありません。"""
SCOPES = {
    "sonnet": "観点: 差分の誤り、漏れ、既存の記述との食い違い。原則 (P・D・T) に外れる点は番号を添えてください。",
    "opus": "観点: 全体チェック。差分だけでなく PR 全体を見て、issue の受け入れ条件を 1 つずつ確かめ、"
    "関係する既存のファイルとの整合、安全への影響、説明と実物の一致を確かめてください。",
}

# ─── モデルと上限 (上限は、承認者がコメントしたら数え直す) ────────────────
MODELS = {"sonnet": "sonnet", "opus": "opus"}
LIMITS = {"sonnet": 6, "opus": 2}
TIMEOUT = 1800

# ─── 名義と認証 ──────────────────────────────────────────────────────────
# PATH で探さない。素の gh が選ばれると、App でない名義で書き込みうる
GH = str(Path.home() / ".local/bin/gh")
DEV_LOGIN = "farmverse-claude-dev[bot]"
CONFIG = Path.home() / ".config/farmverse/pr-review.env"


# ─── 道具を変えるとき ──────────────────────────────────────────────────────
# develop と違う版で投稿できるのは、このブランチ名で、このディレクトリを変える PR だけ
TOOL_BRANCH = "tool/"
TOOL_DIR = "tools/pr-review/"


# ─── 承認 ────────────────────────────────────────────────────────────────
def approver(read_main):
    """すべてを承認できる人のログイン名。main の RELEASE.md の「承認者の一覧」から読む。"""
    section = read_main("docs/RELEASE.md").split("### 承認者の一覧", 1)[1]
    return re.search(r"^\|[^|]*\|\s*`([\w-]+)`\s*\|\s*すべて\s*\|", section, re.M)[1]


def owned(path, codeowners):
    """path が CODEOWNERS に当たるか。迷う形は、当たる側にする。"""
    for row in codeowners.splitlines():
        words = row.split()
        if not words or words[0].startswith("#"):
            continue
        pattern = words[0]
        anchored = "/" in pattern.rstrip("/")
        pattern = pattern.lstrip("/")
        if anchored:
            if pattern.endswith("/"):
                if path.startswith(pattern):
                    return True
            elif fnmatch.fnmatchcase(path, pattern) or path.startswith(pattern + "/"):
                return True
        elif any(fnmatch.fnmatchcase(part, pattern.rstrip("/")) for part in path.split("/")):
            return True
    return False


def approval_required(pr, files, gh, read_base):
    """CLAUDE.md の「マージとリリースの条件」と、マージ先の ruleset で決める。"""
    base = pr["base"]["ref"]
    if base == "main" or any(label["name"] == "needs-owner" for label in pr["labels"]):
        return True
    codeowners = read_base(".github/CODEOWNERS")
    names = [f[key] for f in files for key in ("filename", "previous_filename") if f.get(key)]
    if any(owned(name, codeowners) for name in names):
        return True
    # ruleset が承認を必須にしている間は、依頼しないと PR が黙って止まる。件数が 0 になれば、上の条件だけになる
    return any(rule["parameters"]["required_approving_review_count"] > 0
               for rule in gh.get(f"rules/branches/{base}") if rule["type"] == "pull_request")
