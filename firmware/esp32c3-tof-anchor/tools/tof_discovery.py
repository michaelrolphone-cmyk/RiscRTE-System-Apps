"""Compact FTM peer identity announcements; never ranging measurements."""
import ipaddress
import json
import re
from concurrent.futures import ThreadPoolExecutor

def discovery_records(solution):
    identities={}
    endpoints=set()
    for anchor in solution.get("anchors",[]):
        if anchor.get("received_age_s",float("inf"))>30:
            continue
        try:
            endpoint=str(ipaddress.IPv4Address(anchor.get("ip","")))
            endpoints.add(endpoint)
        except ipaddress.AddressValueError:
            pass
        candidates=[dict(bssid=anchor.get("bssid"),ssid=anchor.get("ssid"),
                         channel=anchor.get("channel"))]
        for peer in anchor.get("ranges",[]):
            if peer.get("seen_age_ms",float("inf"))<=60000:
                candidates.append(dict(bssid=peer.get("target_bssid"),
                                       ssid=peer.get("ssid"),channel=peer.get("channel")))
        for peer in candidates:
            mac=str(peer.get("bssid") or "").lower()
            channel=peer.get("channel");ssid=peer.get("ssid")
            if (not re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}",mac)
                    or not isinstance(ssid,str) or not ssid.startswith("C3-TOF-")
                    or not isinstance(channel,int) or isinstance(channel,bool)
                    or not 1<=channel<=14):
                continue
            identities[mac]=dict(schema="rover.tof.responder/1",bssid=mac,ssid=ssid,
                                 channel=channel,ftm_responder=True)
    return list(identities.values()),sorted(endpoints)

def publish_responders(sock,solution,port):
    records,endpoints=discovery_records(solution)
    return send_responders(sock, records, endpoints, port)

def send_responders(sock, records, endpoints, port, stopping=None):
    sent=errors=0
    for record in records:
        payload=json.dumps(record,separators=(",",":")).encode()
        for endpoint in endpoints:
            if stopping is not None and stopping.is_set():
                return dict(responders=len(records),endpoints=len(endpoints),sent=sent,errors=errors)
            try:
                sock.sendto(payload,(endpoint,port));sent+=1
            except (OSError, ValueError):
                errors+=1
    return dict(responders=len(records),endpoints=len(endpoints),sent=sent,errors=errors)

class ResponderPublisher:
    """One outstanding discovery batch; report only completed send receipts."""
    def __init__(self, sock, port, stopping):
        self.sock, self.port, self.stopping = sock, port, stopping
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tof-responder-announcement")
        self.pending = None
        self.next_send = 0.
        self.completed = dict(responders=0, endpoints=0, sent=0, errors=0)

    def update(self, solution, now):
        if self.pending is not None and self.pending.done():
            self.completed = self.pending.result()
            self.pending = None
        if self.pending is None and now >= self.next_send:
            records, endpoints = discovery_records(solution)
            self.next_send = now + 5.
            self.pending = self.pool.submit(send_responders, self.sock, records, endpoints,
                                            self.port, self.stopping)
        return dict(self.completed, pending=self.pending is not None)

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
