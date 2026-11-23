"""Which page messages the desk assistant shows a face for (ui/integrated/shared/decorations.js, signalKind), in every
interface language: the page goes by the Chinese wording a message was translated from (i18n.js, note and chinese).
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess

import pytest

SHARED = Path(__file__).resolve().parents[1] / "ui" / "integrated" / "shared"
HARNESS = r"""
const fs = require('fs'), vm = require('vm');
global.window = { matchMedia: () => null, addEventListener() {} };
global.document = { readyState: 'loading', addEventListener() {}, documentElement: { lang: process.argv[4] }, body: null };
global.Element = class {};
global.Memorive = {};
for (const file of [process.argv[2], process.argv[3]]) vm.runInThisContext(fs.readFileSync(file, 'utf8'));
const { i18n, decorations } = Memorive;
i18n.define({ 'x.saved': ['{name} 已保存', '{name} saved', '{name} を保存しました'] });
const keyed = i18n.text('x.saved', { name: 'A' }), wording = i18n.chinese(keyed);
for (let i = 0; i < 5000; i++) i18n.note('message ' + i, '消息 ' + i);
process.stdout.write(JSON.stringify({
  keyed, wording,
  unknown: i18n.chinese('never translated'),
  kept: i18n.chinese('message 4999'), dropped: i18n.chinese('message 0'),
  kinds: JSON.parse(fs.readFileSync(0, 'utf8')).map(copy => decorations.signalKind(copy)),
}));
"""
KINDS = {
    "已保存": "SAVE_SUCCESS", "保存成功": "SAVE_SUCCESS", "偏好已保存，排名已更新": "SAVE_SUCCESS",
    "加载失败，请刷新重试": "ERROR_MESSAGE", "已保存，页面刷新失败": "ERROR_MESSAGE", "模型执行异常": "ERROR_MESSAGE",
    "尚未保存": None, "已恢复已保存设置": None, "没有错误消息": None, "0 条错误消息关闭": None, "正在加载…": None, "": None,
}


def run(tmp_path, language):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    harness = tmp_path / "signals.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    done = subprocess.run([node, str(harness), str(SHARED / "i18n.js"), str(SHARED / "decorations.js"), language],
                          input=json.dumps(list(KINDS)), capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_a_message_gives_its_signal_by_the_chinese_wording(tmp_path):
    assert run(tmp_path, "zh-CN")["kinds"] == list(KINDS.values())


@pytest.mark.parametrize("language, shown", [("zh-CN", "A 已保存"), ("en-US", "A saved"), ("ja-JP", "A を保存しました")])
def test_the_wording_of_a_message_is_known_in_every_language(tmp_path, language, shown):
    result = run(tmp_path, language)
    assert (result["keyed"], result["wording"]) == (shown, "A 已保存")
    assert result["unknown"] == "never translated"
    assert (result["kept"], result["dropped"]) == ("消息 4999", "message 0")  # only the latest are kept


@pytest.mark.parametrize("script", ["shared/app.js", "shared/review.js", "shared/structure-review.js", "routes/settings/settings.js",
                                    "routes/settings/update.js", "routes/inbox/research-home.js"])
def test_the_scripts_with_messages_of_their_own_tell_the_wording(script):
    assert "i18n.note(" in (SHARED.parent / script).read_text(encoding="utf-8")
