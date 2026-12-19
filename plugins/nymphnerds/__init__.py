import mobase

from .plugin import NymphNerdsPlugin


def createPlugins() -> list[mobase.IPlugin]:
    return [NymphNerdsPlugin()]
