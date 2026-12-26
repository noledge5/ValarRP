"""The model at home (decision 356)."""

import json
import os
import subprocess
from pathlib import Path

import pytest

from tests.helpers import FakeTransport
from tests.test_web import TO_TOWN, Browser, data_dir, decide, game_db, make_app, tell, test_wiki  # noqa: F401 (fixtures)
from valar import keys, llm
from valar.changes import StoryReply

ADDRESS = "http://192.168.1.20:8080/v1"
MODELS = llm.HttpResponse(200, json.dumps({"data": [{"id": "dory"}]}).encode())


def test_dory_is_entered_checked_chosen_and_asked(game_db, data_dir, test_wiki):
    transport = FakeTransport(MODELS, tell(), decide(TO_TOWN), tell())
    browser = Browser(make_app(data_dir, test_wiki, transport, environ={"FREI_KEY": "k-12345678"}))
    assert '<option value="dory|dory">' not in browser.get("/einstellungen").text
    browser.post("/einstellungen/lokal", {"adresse": ADDRESS})
    page = browser.get("/einstellungen").text
    assert '<option value="dory|dory">' in page and ADDRESS in page and "not needed at home" in page
    assert "<li>dory" not in page  # in no slot: it does not play, not even as the last resort

    browser.post("/einstellungen/kette", {"platz1": "dory|dory"})
    browser.say("Los.")
    asked = transport.requests[-1]
    assert asked["url"] == ADDRESS + "/chat/completions"
    assert asked["body"]["model"] == "dory" and asked["body"]["top_p"] == 0.95
    assert asked["body"]["chat_template_kwargs"] == {"enable_thinking": False}

    browser.post("/einstellungen/lokal", {"adresse": ""})
    assert '<option value="dory|dory">' not in browser.get("/einstellungen").text


@pytest.mark.parametrize("address", ["http://example.com/v1", "https://example.com/v1", "ftp://192.168.1.20/v1", "Unsinn"])
def test_only_addresses_at_home(game_db, data_dir, test_wiki, address):
    transport = FakeTransport()
    browser = Browser(make_app(data_dir, test_wiki, transport, environ={}))
    assert browser.post("/einstellungen/lokal", {"adresse": address}).code == 400
    assert not (Path(data_dir) / keys.LOCAL_FILE).exists() and not transport.requests


def test_a_broken_file_is_no_model(tmp_path):
    (tmp_path / keys.LOCAL_FILE).write_text('{"address": "http://example.com/v1"}')
    assert keys.load_local(tmp_path) is None


def test_the_script_refuses_nonsense_before_it_fetches(tmp_path):
    script = Path(__file__).parent.parent / "tools" / "dory.sh"
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path)}
    assert subprocess.run(["bash", "-n", script]).returncode == 0
    assert subprocess.run(["bash", script, "start"], env=env | {"DORY_LOOPS": "9"}, capture_output=True).returncode == 2
    assert not (tmp_path / "dory").exists()


def test_nvidia_is_offered_and_plays_only_in_a_slot(game_db, data_dir, test_wiki):
    transport = FakeTransport(decide(TO_TOWN), tell())
    browser = Browser(make_app(data_dir, test_wiki, transport, environ={"FREI_KEY": "k-12345678", "NVIDIA_API_KEY": "nvapi-12345678"}))
    page = browser.get("/einstellungen").text
    choice = "nvidia|nvidia/nemotron-3.5-super-vl-120b-a12b"
    assert f'<option value="{choice}">' in page and "<li>nvidia" not in page and "nvapi" not in page
    browser.post("/einstellungen/kette", {"platz1": choice})
    browser.say("Los.")
    asked = transport.requests[0]
    assert asked["url"] == "https://integrate.api.nvidia.com/v1/chat/completions"
    assert asked["body"]["model"] == "nvidia/nemotron-3.5-super-vl-120b-a12b"


def test_nemotron_does_not_think_while_the_player_waits():
    assert llm.thinking("nvidia/nemotron-3.5-super-vl:free", "zug") == {"enabled": False}
    assert llm.thinking("nvidia/nemotron-3.5-super-vl:free", "eigene") == {"enabled": False}
    assert llm.thinking("deepseek/deepseek-v4-flash", "eigene") == {"effort": "low"}


UNCENSORED_KEYS = {"FREI_KEY": "k-12345678", "OPENUNCENSORED_API_KEY": "ou-12345678"}


def test_openuncensored_is_offered_with_the_models_tried(game_db, data_dir, test_wiki):
    transport = FakeTransport(decide(TO_TOWN), tell())
    browser = Browser(make_app(data_dir, test_wiki, transport, environ=UNCENSORED_KEYS))
    page = browser.get("/einstellungen").text
    for model in ("deepseek-v4.1-flash-1214-uncensored", "qwen3.8-27b-uncensored", "glm-5.3-uncensored", "muse-glimmer-1.5-30b-uncensored"):
        assert f'<option value="openuncensored|{model}">' in page
    assert "<li>openuncensored" not in page and "ou-1234" not in page
    browser.post("/einstellungen/kette", {"platz1": "openuncensored|glm-5.3-uncensored"})
    browser.say("Los.")
    asked = transport.requests[0]
    assert asked["url"] == "https://api.openuncensored.com/v1/chat/completions"
    assert asked["body"]["model"] == "glm-5.3-uncensored" and asked["body"]["chat_template_kwargs"] == {"enable_thinking": False}
    assert keys.load_chain(data_dir)[0].output_eur_per_million == 1.281  # the budget counts it


def test_openuncensored_in_the_file_stands_under_any_name(tmp_path):
    mine = llm.ProviderSettings(name="mine", base_url="https://api.openuncensored.com/v1", model="a-thinking", key_env="MY_KEY")
    names = [p.name for p in keys.with_offered(llm.ModelSettings(provider=(mine,)), tmp_path).provider]
    assert names == ["mine", "nvidia"] and "glm-5.3-uncensored" in {o.model for o in keys.tried_models(mine)}
    assert llm.template_thinking(mine) is None
    assert llm.template_thinking(mine.model_copy(update={"model": "a"})) is False
    assert llm.template_thinking(mine.model_copy(update={"model": "a", "thinking": True})) is True


@pytest.mark.parametrize("text", ["x — placeholder — will replace", "placeholder will be replaced"])
def test_a_placeholder_is_no_story(text):
    with pytest.raises(ValueError, match="placeholder"):
        StoryReply(text=text)
    assert StoryReply(text="The placeholder stone in the wall comes loose. Behind it lies a letter.")
