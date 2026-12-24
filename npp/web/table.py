# Authored by Max (https://meta.wikimedia.org/wiki/User:Max)
# SPDX-License-Identifier: GPL-3.0-or-later
from datetime import datetime


class Table:
    # one table for the page, the json and the wikitext. columns are (key, name, kind)
    # kinds: page, user, reviewer, creator, time, number, status, labels, text
    def __init__(self, columns, rows, title="", empty="Nothing found."):
        self.columns, self.rows, self.title, self.empty = columns, rows, title, empty

    def part(self, first, number):
        return Table(self.columns, self.rows[first:first + number], self.title, self.empty)

    def data(self):
        return [{key: plain(row.get(key)) for key, _, _ in self.columns} for row in self.rows]

    def wikitext(self):
        text = '{| class="wikitable sortable"\n' + "".join(f"! {name}\n" for _, name, _ in self.columns)
        for row in self.rows:
            text += "|-\n" + "".join(f"| {cell(row.get(key), kind)}\n" for key, _, kind in self.columns)
        return text + "|}"


def plain(value):
    return f"{value:%Y-%m-%dT%H:%M:%SZ}" if isinstance(value, datetime) else value


def cell(value, kind):
    if value is None or value == "" or value == []:
        return ""
    if kind == "page":
        return f"[[:{value}]]"
    if kind in ("user", "reviewer", "creator"):
        return f"[[User:{value}|{value}]]"
    if kind == "time":
        return f"{value:%Y-%m-%d %H:%M:%S}"
    if kind == "labels":
        return ", ".join(value)
    return str(value)
