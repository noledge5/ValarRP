"""Setting data from YAML (decision 249): the default setting loads, broken data is refused with a reason."""

import pytest
import yaml
from pydantic import ValidationError

from valar import content, rules, setting


def _rules_data() -> dict:
    return yaml.safe_load((setting.SETTINGS_DIR / "valar1" / "rules.yaml").read_text(encoding="utf-8"))


def test_default_setting_is_loaded_into_rules_and_content():
    assert setting.SETTING.name == "valar1"
    assert rules.ATTRIBUTES == tuple(a.id for a in setting.SETTING.rules.attributes)
    assert set(rules.SKILLS) == set(setting.SETTING.rules.skills)
    assert content.CONTENT.locations[content.GUILD_HALL].name == "Zunfthaus"


def test_unknown_setting_is_refused_with_its_name():
    with pytest.raises(RuntimeError, match="no-such-setting"):
        setting.load("no-such-setting")


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda d: d["attributes"].append(dict(d["attributes"][0])), "duplicate attribute"),
        (lambda d: d["skills"]["SKILL-101"].update(attributes=["XYZ"]), "unknown attributes"),
        (lambda d: d["contest_pairs"].update({"SKILL-201": "SKILL-999"}), "unknown skill"),
        (lambda d: d.update(perception_skill="SKILL-999"), "unknown skill"),
        (lambda d: d["currency"].reverse(), "currency"),
        (lambda d: d["weather"].pop(), "weather"),
        (lambda d: d["stake_cap"].pop("DIFF-07"), "stake_cap"),
        (lambda d: d.update(extra_field=1), "extra"),
    ],
)
def test_broken_rules_data_is_refused(change, reason):
    data = _rules_data()
    change(data)
    with pytest.raises(ValidationError, match=reason):
        setting.RulesData.model_validate(data)


def test_money_is_formatted_by_the_setting_currency():
    assert rules.CURRENCY[-1][1] == 1
    assert rules.format_money(0) == "0 Pfennig"
    assert rules.format_money(123) == "1 Gulden, 2 Groschen, 3 Pfennig"
    assert rules.format_money(10) == "1 Groschen"
