"""The setting's data in German (decision 308)."""

import json

import yaml

from valar import rules, schedule, setting, turn_pipeline

FOLDER = setting.SETTINGS_DIR / setting.DEFAULT_SETTING


def built_in(file_name: str):
    return yaml.safe_load((FOLDER / file_name).read_text(encoding="utf-8"))


def texts(data, path):
    if not path:
        if isinstance(data, str):
            yield data
        return
    key, rest = path[0], path[1:]
    if key == "*":
        for value in (data.values() if isinstance(data, dict) else data or []):
            yield from texts(value, rest)
    elif isinstance(data, dict) and key in data:
        yield from texts(data[key], rest)


def german_start(tmp_path, monkeypatch, own_rules: str | None = None):
    (tmp_path / "werkstatt").mkdir()
    (tmp_path / "werkstatt" / "rules.json").write_text(json.dumps({setting.LANGUAGE_KEY: "German"}), encoding="utf-8")
    if own_rules is not None:
        (tmp_path / "werkstatt" / "data").mkdir()
        (tmp_path / "werkstatt" / "data" / "rules.yaml").write_text(own_rules, encoding="utf-8")
    monkeypatch.setenv(setting.DATA_ENV, str(tmp_path))
    monkeypatch.setattr(setting, "TRANSLATED", {})
    return setting.load.__wrapped__(setting.DEFAULT_SETTING)


def test_every_shown_text_of_the_data_has_a_german_version_and_the_table_has_nothing_stale():
    table = setting.german_table(FOLDER)
    used = set()
    for file_name, paths in setting.GERMAN_FIELDS.items():
        data = built_in(file_name)
        for path in paths:
            used |= set(texts(data, path))
    assert sorted(used - set(table)) == []
    assert sorted(set(table) - used) == []


def test_a_german_game_has_german_skills_kits_and_weekdays_and_the_circles_name_their_effect(tmp_path, monkeypatch):
    german = german_start(tmp_path, monkeypatch)
    skills = {skill.name for skill in german.rules.skills.values()}
    assert german.rules.skills["SKILL-401"].name == "Athletik" and german.rules.attributes[0].name == "Stärke"
    assert german.content["weekdays"][0] == "Montag"
    assert all(circle["effect"] in skills for circle in german.content["circles"].values())
    assert setting.TRANSLATED["Athletics"] == "Athletik"


def test_what_the_author_changed_stays_as_written(tmp_path, monkeypatch):
    own = (FOLDER / "rules.yaml").read_text(encoding="utf-8").replace("name: Athletics", "name: Running")
    german = german_start(tmp_path, monkeypatch, own)
    assert german.rules.skills["SKILL-401"].name == "Running"
    assert german.rules.skills["SKILL-402"].name == "Akrobatik"


def test_an_english_game_keeps_its_data():
    assert setting.SETTING.rules.skills["SKILL-401"].name == "Athletics"


def test_the_prompt_and_the_rules_of_the_code_find_the_german_skill_names(monkeypatch):
    table = {"Athletics": "Athletik", "Persuasion": "Überreden"}
    monkeypatch.setattr(setting, "TRANSLATED", table)
    monkeypatch.setattr(turn_pipeline, "TRANSLATED", table)
    monkeypatch.setattr(rules, "SKILLS", {"SKILL-401": rules.Skill("Athletik", ("STR",), "Körper"),
                                          "SKILL-301": rules.Skill("Überreden", ("CHA",), "Menschen")})
    prompt = turn_pipeline.load_story_prompt()
    assert "Athletik" in prompt and "Athletics" not in prompt and "Überreden" in prompt
    assert turn_pipeline._skill_named("Athletics") == "SKILL-401"


def test_german_titles_grow_with_the_year():
    assert schedule.title_in_year("Erstjahr, sturmgeboren", 2) == "Zweitjahr, sturmgeboren"
    assert schedule.title_in_year("first-year, storm-born", 2) == "second-year, storm-born"
