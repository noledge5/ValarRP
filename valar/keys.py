"""Schlüssel und Budget aus der Weboberfläche (Schritt 3, Entscheidungen 168, 176 und 177).

Ein Schlüssel kann außer aus der Umgebung auch über die Weboberfläche kommen. Er liegt in `schluessel.json` im
Datenordner neben dem Spielstand, nur für den Server lesbar (0600), und gilt nur, wenn die Umgebungsvariable fehlt.
Nie in Datenbank, Repo, Protokoll oder Fehlermeldung; angezeigt werden nur die letzten vier Zeichen.

Die Grenzen des Budgets lassen sich in der Weboberfläche ändern und liegen dann in `budget.json`; sie gehen den
Werten aus `modelle.toml` vor. Ob die Seite Vorschläge des Modells zeigt (Entscheidung 201), steht in `anzeige.json`,
die gewählten Plätze 1 bis 3 der Rotation in `kette.json` (Entscheidung 236).
Alles ist Einstellung, kein Spielzustand.
"""

import json
import os
import re
import tempfile
from collections import ChainMap
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

from valar import llm

KEY_FILE = "schluessel.json"
BUDGET_FILE = "budget.json"
CHAIN_FILE = "kette.json"
LOCAL_FILE = "lokal.json"
LOCAL_KEY = "LOCAL_MODEL_KEY"
LOCAL_NAME = "dory"  # the provider's name, and the model's name at the server (--alias)
NO_KEY_NEEDED = "no-key-needed"  # sent where the server at home asks for none
CHAIN_SLOTS = 3  # Plätze der Rotation, die man auf der Seite wählt (Entscheidung 236)
KEY_ENV = re.compile(r"^[A-Z][A-Z0-9_]*$")
KEY = re.compile(r"^[\x21-\x7e]{8,400}$")  # druckbar, ohne Leerzeichen: steht später im Kopf `Authorization`
SHOWN = 4  # so viele Zeichen am Ende zeigt die Seite


class KeyInputError(ValueError):
    """Falscher Name oder falscher Schlüssel. Die Meldung enthält nie den Schlüssel."""


class KeyStore:
    """Schlüssel je Umgebungsvariable in einer eigenen Datei im Datenordner."""

    def __init__(self, data_dir: str | Path) -> None:
        self.path = Path(data_dir) / KEY_FILE

    def read(self) -> dict[str, str]:
        """Alle gültigen Einträge. Fehlt die Datei oder ist sie kaputt, gibt es keine."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict):
            return {}
        return {
            name: key
            for name, key in data.items()
            if isinstance(name, str) and isinstance(key, str) and KEY_ENV.match(name) and KEY.match(key)
        }

    def set(self, key_env: str, key: str) -> None:
        key = key.strip()
        if not KEY_ENV.match(key_env):
            raise KeyInputError("Unknown environment variable.")
        if not KEY.match(key):
            raise KeyInputError("A key has 8 to 400 characters, without spaces or umlauts.")
        self._write(self.read() | {key_env: key})

    def delete(self, key_env: str) -> None:
        stored = self.read()
        if stored.pop(key_env, None) is not None:
            self._write(stored)

    def environ(self, environ: Mapping[str, str] = os.environ) -> Mapping[str, str]:
        """Für den Modell-Client: die Umgebung geht vor, die Datei gilt, wenn die Variable fehlt."""
        return ChainMap({k: v for k, v in environ.items() if v}, self.read(), {LOCAL_KEY: NO_KEY_NEEDED})

    def _write(self, keys: dict[str, str]) -> None:
        _replace(self.path, json.dumps(keys))

def key_state(key_env: str, environ: Mapping[str, str], store: KeyStore) -> tuple[str, str | None]:
    """Woher der Schlüssel kommt: ("env", None), ("file", letzte Zeichen) oder ("missing", None)."""
    if environ.get(key_env):
        return "env", None
    key = store.read().get(key_env)
    if key:
        return "file", key[-SHOWN:]
    return ("unneeded" if key_env == LOCAL_KEY else "missing"), None


def local_provider(address: str) -> llm.ProviderSettings:
    """Dory 2.0 on a machine at home (decision 356). ValueError if the address leaves the home network."""
    provider = llm.ProviderSettings(
        name=LOCAL_NAME, base_url=address, model=LOCAL_NAME, key_env=LOCAL_KEY, temperature=1.0, top_p=0.95,  # NVIDIA's advice
        thinking=False, max_tokens=4000, first_token_s=180, timeout_s=300,  # it reads 10,000 tokens before the first word
    )
    if not llm.home_host(urlsplit(provider.base_url).hostname or ""):
        raise ValueError("The address must be in the home network or the tailnet")
    return provider


def load_local(data_dir: str | Path) -> llm.ProviderSettings | None:
    """The model at home, or None when no address is set or the file is broken."""
    try:
        return local_provider(json.loads((Path(data_dir) / LOCAL_FILE).read_text(encoding="utf-8"))["address"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save_local(data_dir: str | Path, provider: llm.ProviderSettings | None) -> None:
    path = Path(data_dir) / LOCAL_FILE
    if provider is None:
        path.unlink(missing_ok=True)
    else:
        _replace(path, json.dumps({"address": provider.base_url}))


# NVIDIA's hosted models (decision 357): an account's free key, about 40 requests a minute
NVIDIA = llm.ProviderSettings(name="nvidia", base_url="https://integrate.api.nvidia.com/v1", model="nvidia/nemotron-3.5-super-vl-120b-a12b",
                              key_env="NVIDIA_API_KEY", thinking=False, max_tokens=4000, first_token_s=40, timeout_s=90)


# Uncensored models of openuncensored.com (decision 358), prepaid. The author's model first, then the others tried with it.
UNCENSORED = llm.ProviderSettings(name="openuncensored", base_url=f"https://{llm.UNCENSORED_HOST}/v1", model="deepseek-v4.1-flash-1214-uncensored",
                                  key_env="OPENUNCENSORED_API_KEY", input_eur_per_million=0.32, output_eur_per_million=1.281,
                                  max_tokens=4000, first_token_s=40, timeout_s=90)
UNCENSORED_MODELS = (
    llm.ModelOption(UNCENSORED.model, UNCENSORED.input_eur_per_million, UNCENSORED.output_eur_per_million),
    llm.ModelOption("qwen3.8-27b-uncensored", 0.116, 0.582),
    llm.ModelOption("glm-5.3-uncensored", 0.379, 1.281),
    llm.ModelOption("muse-glimmer-1.5-30b-uncensored", 0.146, 0.582),
)


def tried_models(provider: llm.ProviderSettings) -> tuple[llm.ModelOption, ...]:
    """Models to choose before the provider's list is loaded."""
    return UNCENSORED_MODELS if llm.uncensored_host(provider) else ()


def with_offered(settings: llm.ModelSettings, data_dir: str | Path) -> llm.ModelSettings:
    """The providers of the file, then those the page offers by itself: NVIDIA, OpenUncensored and the model at home. A
    provider of that name in the file stands, and OpenUncensored under any name."""
    names = {p.name for p in settings.provider} | {UNCENSORED.name for p in settings.provider if llm.uncensored_host(p)}
    offered = tuple(p for p in (NVIDIA, UNCENSORED, load_local(data_dir)) if p is not None and p.name not in names)
    return settings.model_copy(update={"provider": (*settings.provider, *offered)}) if offered else settings


def load_budget(data_dir: str | Path) -> llm.BudgetSettings | None:
    """Die Grenzen aus der Weboberfläche, oder None, wenn keine gesetzt oder die Datei kaputt ist."""
    try:
        data = json.loads((Path(data_dir) / BUDGET_FILE).read_text(encoding="utf-8"))
        return llm.BudgetSettings.model_validate(data)
    except (OSError, ValueError):
        return None


def save_budget(data_dir: str | Path, budget: llm.BudgetSettings) -> None:
    _replace(Path(data_dir) / BUDGET_FILE, budget.model_dump_json())

class ChainSlot(BaseModel):
    """Ein gewählter Platz der Rotation: Anbieter aus `modelle.toml`, Modell aus seiner Liste, Preise von dort."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: str = Field(min_length=1, max_length=40)
    model: str = Field(pattern=r"^[\w.:/@+-]{1,120}$")  # geht in jeden Aufruf: keine Leerzeichen, keine Steuerzeichen
    input_eur_per_million: float | None = Field(default=None, ge=0)
    output_eur_per_million: float | None = Field(default=None, ge=0)


def load_chain(data_dir: str | Path) -> list[ChainSlot]:
    """Die gewählten Plätze, oder keine, wenn nichts gewählt oder die Datei kaputt ist."""
    try:
        data = json.loads((Path(data_dir) / CHAIN_FILE).read_text(encoding="utf-8"))
        return [ChainSlot.model_validate(slot) for slot in data][:CHAIN_SLOTS]
    except (OSError, ValueError, TypeError):
        return []


def save_chain(data_dir: str | Path, chain: list[ChainSlot]) -> None:
    _replace(Path(data_dir) / CHAIN_FILE, json.dumps([slot.model_dump() for slot in chain]))


def apply_chain(settings: llm.ModelSettings, chain: list[ChainSlot]) -> llm.ModelSettings:
    """Die gewählten Plätze vorn, je als eigener Anbieter „1. openrouter“ (eigene Ruhe, Entscheidung 223), danach die
    Anbieter aus `modelle.toml` als Rückfall, außer einem, der schon mit demselben Modell vorn steht. Ein Preis, den die
    Liste nicht kennt, kommt vom Anbieter aus der Datei."""
    providers = {p.name: p for p in settings.provider}
    front = []
    for number, slot in enumerate(chain, start=1):
        base = providers.get(slot.provider)
        if base is None:
            continue
        prices = {k: v for k in ("input_eur_per_million", "output_eur_per_million") if (v := getattr(slot, k)) is not None}
        front.append(base.model_copy(update={"name": f"{number}. {base.name}"[:40], "model": slot.model, **prices}))
    if not front:
        return settings
    chosen = {(slot.provider, slot.model) for slot in chain}
    rest = tuple(p for p in settings.provider if (p.name, p.model) not in chosen)
    return settings.model_copy(update={"provider": (*front, *rest)})


def effective_settings(settings: llm.ModelSettings, data_dir: str | Path) -> llm.ModelSettings:
    """Die Einstellungen aus der Datei, mit Budget-Grenzen und gewählter Rotation aus der Weboberfläche, falls gesetzt."""
    budget = load_budget(data_dir)
    settings = settings if budget is None else settings.model_copy(update={"budget": budget})
    chain = load_chain(data_dir)
    if not chain:
        return settings
    chosen = apply_chain(with_offered(settings, data_dir), chain)
    # what the page offers by itself plays only where a slot names it: a PC that is off would hold up the fallback (356)
    offered = {NVIDIA.name, UNCENSORED.name, LOCAL_NAME} - {p.name for p in settings.provider}
    return chosen.model_copy(update={"provider": tuple(p for p in chosen.provider if p.name not in offered)})


def _replace(path: Path, text: str) -> None:
    """Schreibt in eine neue Datei (0600, von `mkstemp`) und tauscht sie dann aus: nie eine halbe Datei."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
