#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Licensed to the Apache Software Foundation (ASF) under one or more
# contributor license agreements.  See the NOTICE file distributed with
# this work for additional information regarding copyright ownership.
# The ASF licenses this file to You under the Apache License, Version 2.0
# (the "License"); you may not use this file except in compliance with
# the License.  You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import asfquart
import asfquart.auth
import asfquart.session
import quart
import typing
import tarfile
import io
import time
from contextlib import contextmanager

"""Data export end point for ASFMM"""


APP = asfquart.APP

@contextmanager
def add_zip_entry(tar, name):
    file = io.BytesIO()
    wrapper = io.TextIOWrapper(file, encoding='UTF-8')
    yield wrapper
    wrapper.flush()
    info = tarfile.TarInfo(name=name)
    info.size = file.tell()
    file.seek(0,0)
    info.mtime = int(time.time())
    tar.addfile(tarinfo=info, fileobj=file)


@APP.route("/export")
@asfquart.auth.require()
async def process_export() -> typing.Any:
    """Export data:
    attendance.txt - list of attendees (including proxies)
    proxies-counted.txt - (quorum minus in-person attendance)
    auditlog.txt - the audit log
    chat-{room}.txt - chat content (excluding [off])
    """
    session = await asfquart.session.read()
    whoami = session.uid
    if whoami.startswith("guest_"):
        return {"success": False, "message": "Guests cannot export data"}

    out = io.BytesIO()
    tar = tarfile.open(mode="w:gz", fileobj=out)

    # Export attendance
    with add_zip_entry(tar, "attendance.txt") as file:
        for record in sorted(APP.state.quorum.members):
            file.write(record)
            file.write("\n")

    # Export proxy attendance (quorum minus in-person attendance)
    with add_zip_entry(tar, "proxies-counted.txt") as file:
        for record in sorted(APP.state.quorum.proxies):
            file.write(record)
            file.write("\n")

    # Export audit log
    with add_zip_entry(tar, "auditlog.txt") as file:
        for row in APP.state.db.fetch("auditlog", limit=0):
            file.write(f"[{time.ctime(row['timestamp'])}] {row ['uid']} {row['action']}\n")

    # Export chat logs
    for room in APP.state.rooms:
        with add_zip_entry(tar, f"chat-{room.name}.txt") as file:
            for message in room.messages:
                for line in message["message"].split("\n"):
                    if not line.startswith("[off]"):  # Don't export the off-the-record stuff
                        file.write(f"[{time.ctime(message['timestamp'])}] {message['realname']} ({message['sender']}): {line}\n")

    # Close up and send
    tar.close()
    headers = {
        'Content-Disposition': 'attachment; filename=asfmm.tgz',
        "Content-Type": 'application/tgz'
    }
    response = quart.Response(out.getvalue(), headers=headers)
    return response
