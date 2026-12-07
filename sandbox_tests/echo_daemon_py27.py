# -*- coding: utf-8 -*-
"""Py2.7 最小回显 daemon：隔离验证 stdin/stdout 管道行为。"""
import codecs
import sys

reader = codecs.getreader("utf-8")(sys.stdin)
writer = codecs.getwriter("utf-8")(sys.stdout)
sys.stderr.write("echo-daemon ready py=%s\n" % sys.version.split()[0])
sys.stderr.flush()
for line in iter(reader.readline, ""):
    line = line.strip()
    if line == "__EXIT__":
        break
    writer.write("GOT:" + line + "\n")
    writer.flush()
