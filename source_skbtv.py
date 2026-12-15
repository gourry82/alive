from __future__ import annotations

from collections import OrderedDict
from urllib.parse import urlencode

import requests

from .model import ChannelItem
from .setup import P
from .source_base import SourceBase

logger = P.logger
package_name = P.package_name
ModelSetting = P.ModelSetting


class SourceSKBTV(SourceBase):
    source_id = "skbtv"

    def __init__(self):
        self._meta: dict[str, dict] = {}

    @staticmethod
    def _cas_url() -> str:
        return (ModelSetting.get("skbtv_cas_url") or "").strip().rstrip("/")

    @staticmethod
    def _proxy_url() -> str:
        return (ModelSetting.get("skbtv_proxy_url") or "").strip().rstrip("/")

    @staticmethod
    def _receive_mode() -> str:
        return (ModelSetting.get("skbtv_receive_mode") or "proxy").strip()

    def load_channels(self) -> None:
        meta = {}
        cas_url = self._cas_url()
        if not cas_url:
            logger.warning("SKBTV CAS URL이 설정되지 않았습니다.")
            self.channels = OrderedDict()
            self._meta = {}
            return

        show_paid = ModelSetting.get_bool("skbtv_show_paid")
        show_adult = ModelSetting.get_bool("skbtv_show_adult")

        try:
            resp = requests.get(f"{cas_url}/channels", timeout=10)
            if resp.status_code == 503:
                logger.warning("SKBTV CAS 채널 목록 준비 중(503 not_ready). 1~2분 후 새로고침하세요.")
                self.channels = OrderedDict()
                self._meta = {}
                return
            resp.raise_for_status()
            raw_dict = resp.json()
        except Exception:
            logger.exception("SKBTV /channels 조회 중 예외:")
            self.channels = OrderedDict()
            self._meta = {}
            return

        items = []
        for ch_key, ch in raw_dict.items():
            if not isinstance(ch, dict):
                continue
            if bool(ch.get("pay", False)) and not show_paid:
                continue
            if bool(ch.get("adult", False)) and not show_adult:
                continue

            multicast_ip = str(ch.get("multicast_ip") or "").strip()
            if not multicast_ip:
                continue
            port = int(ch.get("port") or 49220)
            number_str = str(ch.get("number") or "").strip()
            sort_num = int(number_str) if number_str.isdigit() else 99999

            item = ChannelItem(
                source=self.source_id,
                channel_id=ch_key,
                name=ch.get("name") or ch_key,
                icon=ch.get("icon") or "",
                is_tv=True,
            )
            items.append((sort_num, ch_key, item))
            meta[ch_key] = {
                "sid": str(ch.get("sid") or ""),
                "multicast_ip": multicast_ip,
                "port": port,
                "scrambled": bool(ch.get("scrambled", True)),
            }

        items.sort(key=lambda x: (x[0], x[1]))
        ret = [x[2] for x in items]
        self._meta = meta
        self.channels = OrderedDict((c.channel_id, c) for c in ret)

    def get_stream_url(self, channel_id: str) -> str:
        _ = self.channels[channel_id]
        ch = self._meta[channel_id]

        cas_url = self._cas_url()
        mode = self._receive_mode()
        mcast = f"{ch['multicast_ip']}:{ch['port']}"
        sid = ch["sid"]
        scrambled = ch["scrambled"]

        if mode == "proxy":
            proxy_url = self._proxy_url()
            if not scrambled and proxy_url:
                return f"{proxy_url}/udp/{mcast}"
            params = {"sid": sid, "mcast": mcast, "mode": "proxy"}
            if proxy_url:
                params["proxy_url"] = proxy_url
            return f"{cas_url}/{channel_id}?{urlencode(params)}"

        params = {"sid": sid, "mcast": mcast, "mode": "multicast"}
        if not scrambled:
            params["clear"] = "1"
        return f"{cas_url}/{channel_id}?{urlencode(params)}"

    def make_m3u8(self, channel_id: str, mode: str, quality: str) -> tuple[str, str | dict]:
        url = self.get_stream_url(channel_id)
        return "ts_proxy", url
