import asyncio
import json
import logging
import time
from collections.abc import Generator
from pathlib import Path
from typing import Self

from gfl2logger.gfl2.data import DATA_TYPES

logger = logging.getLogger(__name__)


class Payload:
    def __init__(self, b: bytearray, msg_id=-1):
        if len(b) < 4:
            raise ValueError(
                f"cannot construct payload with less than 4 bytes, b={b.hex()}"
            )
        self.msg_id = msg_id
        self.end_of_msg = False
        self.type = int.from_bytes(b[0:2], "little")
        self.len = int.from_bytes(b[2:4], "little") + 4
        if self.len > len(b):
            raise ValueError(
                f"not enough data to construct payload, expected_len={self.len}, len(b)={len(b)}, b={b.hex()}"
            )
        self.data = bytes(b[4 : self.len])

    @classmethod
    def from_sequence(cls, b: bytearray, msg_id=-1) -> Generator[Self]:
        i = 0
        while i < len(b):
            try:
                payload = cls(b[i:], msg_id)
            except Exception as e:
                logger.error(
                    f"Malformed payload at offset={i} (msg_id={msg_id}), stopping sequence: {e}"
                )
                break

            i += payload.len
            if i >= len(b):
                payload.end_of_msg = True
            yield payload


class GFL2Parser:
    def __init__(self):
        self.msg_queue: asyncio.Queue[bytes] = asyncio.Queue()
        self.payload_queue: asyncio.Queue[Payload] = asyncio.Queue()
        self.active = True
        self._dump_seq = 0

        # Store task references in a set to prevent Garbage Collection in Python 3.11+
        self._background_tasks = set()

        task1 = asyncio.create_task(self.parse_message())
        task2 = asyncio.create_task(self.parse_payload())

        self._background_tasks.add(task1)
        self._background_tasks.add(task2)

        task1.add_done_callback(self._background_tasks.discard)
        task2.add_done_callback(self._background_tasks.discard)

    def stop(self) -> None:
        self.active = False
        # Python 3.11 safe queue shutdown handling
        if hasattr(self.msg_queue, "shutdown"):
            self.msg_queue.shutdown()
            self.payload_queue.shutdown()
        else:
            while not self.msg_queue.empty():
                try:
                    self.msg_queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
            while not self.payload_queue.empty():
                try:
                    self.payload_queue.get_nowait()
                except asyncio.QueueEmpty:
                    break

    async def on_message(self, content: bytes) -> None:
        if not self.active:
            return
        await self.msg_queue.put(content)

    async def parse_message(self) -> None:
        buffer = bytearray()
        total_len = 0
        msg_id = -1

        while self.active:
            try:
                content = await self.msg_queue.get()
            except (getattr(asyncio, "QueueShutDown", Exception)):
                break

            buffer.extend(content)

            while True:
                if total_len == 0:
                    # Wait for more bytes if header is split across TCP chunks
                    if len(buffer) < 5:
                        break

                    msg_id = int.from_bytes(buffer[0:3], "little")
                    total_len = int.from_bytes(buffer[3:5], "little") + 5

                # Wait for full frame before slicing payloads
                if total_len > len(buffer):
                    break

                for payload in Payload.from_sequence(buffer[5:total_len], msg_id):
                    await self.payload_queue.put(payload)

                # End of message
                if total_len == len(buffer):
                    buffer.clear()
                    total_len = 0
                    msg_id = -1
                    break

                # Advance to next message in buffer
                buffer = buffer[total_len:]
                total_len = 0
                msg_id = -1

    def _next_dump_prefix(self) -> str:
        self._dump_seq += 1
        timestamp = int(time.time() * 1000)
        return f"{timestamp}_{self._dump_seq:06d}"

    async def parse_payload(self) -> None:
        prev_payload: Payload | None = None
        prev_data = None

        # Ensure dumps directory exists
        dump_dir = Path("dumps")
        dump_dir.mkdir(exist_ok=True)

        while self.active:
            try:
                payload = await self.payload_queue.get()
            except (getattr(asyncio, "QueueShutDown", Exception)):
                break

            logger.debug(
                f"PLD: msg_id={payload.msg_id}, eom={payload.end_of_msg}, type={payload.type}, len={payload.len}"
            )

            # --- DUMP EVERY INTERCEPTED PACKET ---
            try:
                prefix = self._next_dump_prefix()
                if payload.type in DATA_TYPES:
                    # Packet matched a known Protobuf schema -> JSON
                    data_obj = DATA_TYPES[payload.type](payload.data)
                    raw_dicts = list(data_obj.to_raw_dicts())
                    dump_file = (
                        dump_dir
                        / f"{prefix}_msg_{payload.msg_id}_type_{payload.type}.json"
                    )
                    with open(dump_file, "w", encoding="utf-8") as f:
                        json.dump(raw_dicts, f, indent=2, ensure_ascii=False)
                else:
                    # Unknown/unmapped packet -> Raw hex output
                    raw_file = (
                        dump_dir
                        / f"{prefix}_msg_{payload.msg_id}_type_{payload.type}_raw.txt"
                    )
                    with open(raw_file, "w", encoding="utf-8") as f:
                        f.write(f"Msg ID: {payload.msg_id}\n")
                        f.write(f"Type ID: {payload.type}\n")
                        f.write(f"Length: {payload.len}\n")
                        f.write(f"Hex Data: {payload.data.hex()}\n")
            except Exception as dump_err:
                logger.error(f"Failed dumping packet type={payload.type}: {dump_err}")
            # -------------------------------------

            # prev_payload exists
            if prev_payload is not None and prev_data is not None:
                # can append
                if prev_payload.type == payload.type and (
                    prev_payload.msg_id == 0 or prev_payload.msg_id == payload.msg_id
                ):
                    prev_payload = payload
                    prev_data.append(payload.data)

                    # end of message, export
                    if payload.msg_id != 0 and payload.end_of_msg:
                        try:
                            await prev_data.export()
                        except Exception as e:
                            logger.error(f"Unable to export prev_data, exception={e}")
                        prev_payload = None
                        prev_data = None
                    continue

                # cannot append, export prev_data
                try:
                    await prev_data.export()
                except Exception as e:
                    logger.error(f"Unable to export prev_data, exception={e}")
                prev_payload = None
                prev_data = None

            # no prev_payload

            # ignore unrecognized payload
            if payload.type not in DATA_TYPES:
                continue

            data = DATA_TYPES[payload.type](payload.data)

            # end of message, export
            if payload.msg_id != 0 and payload.end_of_msg:
                try:
                    await data.export()
                except Exception as e:
                    logger.error(f"Unable to export data, exception={e}")
                continue

            prev_payload = payload
            prev_data = data