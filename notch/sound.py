"""Sound output picker (Dec 4). Four outputs only. One tap connects a paired
Bluetooth device that is off, then makes it the Windows default output.

Connecting uses the Bluetooth audio driver's own one shot reconnect
(KSPROPERTY_ONESHOT_RECONNECT through IKsControl, the same call ToothTray
uses), so no window or Windows settings page ever opens."""
import ctypes
import logging
import threading
import time
from ctypes import HRESULT, POINTER, c_uint, c_ulong, c_void_p, c_wchar_p
from ctypes.wintypes import BOOL, DWORD

import comtypes
from comtypes import COMMETHOD, GUID, IUnknown
from PySide6.QtCore import QObject, QTimer, Signal

log = logging.getLogger("notch")

# key, label on the notch, icon, words to find the Windows output by name
DEVICES = [
    ("laptop", "Laptop", "laptop", "Speaker (Realtek"),
    ("airpods", "AirPods", "buds", "Headphones (AirPods)"),
    ("sony", "Sony", "speaker", "Speakers (Bluetooth speaker)"),
    # living room speaker, Windows still calls it JBL Speaker (Marcus Dec 4)
    ("living", "Living room", "boombox", "Headphones (JBL Speaker)"),
]
CONNECT_WAIT = 10.0     # seconds to wait for a Bluetooth device to come on


class IKsControl(IUnknown):
    _iid_ = GUID("{28F54685-06FD-11D2-B27A-00A0C9223196}")
    _methods_ = [
        COMMETHOD([], HRESULT, "KsProperty", (["in"], c_void_p, "prop"), (["in"], c_ulong, "plen"),
                  (["in"], c_void_p, "data"), (["in"], c_ulong, "dlen"), (["out"], POINTER(c_ulong), "ret")),
    ]


class IConnector(IUnknown):
    _iid_ = GUID("{9C2C4058-23F5-41DE-877A-DF3AF236A09E}")
    _methods_ = [COMMETHOD([], HRESULT, n) for n in (
        "GetType", "GetDataFlow", "ConnectTo", "Disconnect", "IsConnected")] + [
        COMMETHOD([], HRESULT, "GetConnectedTo", (["out"], POINTER(POINTER(IUnknown)), "to")),
    ]


class IDeviceTopology(IUnknown):
    _iid_ = GUID("{2A07407E-6497-4A18-9787-32F79BD0D98F}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetConnectorCount", (["out"], POINTER(c_uint), "n")),
        COMMETHOD([], HRESULT, "GetConnector", (["in"], c_uint, "i"),
                  (["out"], POINTER(POINTER(IConnector)), "c")),
        COMMETHOD([], HRESULT, "GetSubunitCount"),
        COMMETHOD([], HRESULT, "GetSubunit"),
        COMMETHOD([], HRESULT, "GetPartById"),
        COMMETHOD([], HRESULT, "GetDeviceId", (["out"], POINTER(c_wchar_p), "id")),
    ]


class IPart(IUnknown):
    _iid_ = GUID("{AE2DE0E4-5BCA-4F2D-AA46-5D13F8FDB3A9}")
    _methods_ = [COMMETHOD([], HRESULT, n) for n in (
        "GetName", "GetLocalId", "GetGlobalId", "GetPartType", "GetSubType",
        "GetControlInterfaceCount", "GetControlInterface", "EnumPartsIncoming",
        "EnumPartsOutgoing")] + [
        COMMETHOD([], HRESULT, "GetTopologyObject",
                  (["out"], POINTER(POINTER(IDeviceTopology)), "topo")),
    ]


KSPROPSETID_BtAudio = GUID("{7FA06C40-B8F6-4C7E-8556-E8C33A12E54D}")
KSPROPERTY_ONESHOT_RECONNECT, KSPROPERTY_TYPE_GET = 0, 1


class KSPROPERTY(ctypes.Structure):
    _fields_ = [("Set", GUID), ("Id", c_ulong), ("Flags", c_ulong)]


def _enum():
    from pycaw.utils import AudioUtilities
    return AudioUtilities.GetDeviceEnumerator()


def find_outputs():
    """{key: (endpoint id, state)} for the four outputs. State 1 on, 8 paired but off."""
    from pycaw.constants import EDataFlow
    en = _enum()
    col = en.EnumAudioEndpoints(EDataFlow.eRender.value, 0x1 | 0x8)   # active or unplugged
    found = {}
    for i in range(col.GetCount()):
        dev = col.Item(i)
        try:
            name = _friendly(dev)
        except Exception:
            continue
        for key, _, _, match in DEVICES:
            if key not in found and name.startswith(match):
                found[key] = (dev.GetId(), dev.GetState())
    return found


def _friendly(dev):
    from pycaw.api.mmdeviceapi.depend import PROPERTYKEY
    store = dev.OpenPropertyStore(0)
    pk = PROPERTYKEY()
    pk.fmtid = GUID("{a45c254e-df1c-4efd-8020-67d146a850e0}")
    pk.pid = 14                                           # PKEY_Device_FriendlyName
    return store.GetValue(ctypes.pointer(pk)).GetValue()


def default_id():
    try:
        from pycaw.constants import EDataFlow, ERole
        return _enum().GetDefaultAudioEndpoint(EDataFlow.eRender.value, ERole.eMultimedia.value).GetId()
    except Exception:
        return None


def reconnect(endpoint_id):
    """Ask the Bluetooth driver to connect this paired device. No window."""
    en = _enum()
    dev = en.GetDevice(endpoint_id)
    topo = dev.Activate(IDeviceTopology._iid_, comtypes.CLSCTX_ALL, None)
    topo = topo.QueryInterface(IDeviceTopology)
    part = topo.GetConnector(0).GetConnectedTo().QueryInterface(IPart)
    # the Bluetooth driver's filter is its own device, the control lives there
    filt = en.GetDevice(part.GetTopologyObject().GetDeviceId())
    ks = filt.Activate(IKsControl._iid_, comtypes.CLSCTX_ALL, None).QueryInterface(IKsControl)
    prop = KSPROPERTY(KSPROPSETID_BtAudio, KSPROPERTY_ONESHOT_RECONNECT, KSPROPERTY_TYPE_GET)
    try:
        ks.KsProperty(ctypes.addressof(prop), ctypes.sizeof(prop), None, 0)
    except comtypes.COMError as e:
        # 0x80070490 element not found is normal here, the reconnect still starts
        log.info("bt reconnect call returned %s", e.hresult)


def other_active():
    """Ids of outputs that are on but not one of the four (wired headphones and such)."""
    from pycaw.constants import EDataFlow
    col = _enum().EnumAudioEndpoints(EDataFlow.eRender.value, 0x1)
    mine = {i for i, _ in find_outputs().values()}
    return [col.Item(i).GetId() for i in range(col.GetCount()) if col.Item(i).GetId() not in mine]


def set_default(endpoint_id):
    from pycaw.constants import ERole
    from pycaw.utils import AudioUtilities
    AudioUtilities.SetDefaultDevice(endpoint_id, [ERole.eConsole, ERole.eMultimedia,
                                                  ERole.eCommunications])


class Sound(QObject):
    """Keeps the list fresh and does the one tap switch in the background."""
    changed = Signal(dict)     # {"current": key or None, "busy": key or None, "failed": key or None}

    def __init__(self):
        super().__init__()
        self.current = self.busy = self.failed = None
        self.other_id = None
        self.failed_at = 0.0
        self.lock = threading.Lock()
        t = QTimer(self)
        t.timeout.connect(self.refresh)
        t.start(3000)
        self.refresh()

    def _emit(self):
        if self.failed and time.time() - self.failed_at > 4:
            self.failed = None
        self.changed.emit({"current": self.current, "busy": self.busy, "failed": self.failed})

    def refresh(self):
        threading.Thread(target=self._refresh, daemon=True).start()

    def _refresh(self):
        if not self.lock.acquire(blocking=False):
            return
        try:
            comtypes.CoInitialize()
            outs, d = find_outputs(), default_id()
            self.current = next((k for k, (i, _) in outs.items() if i == d), None)
            if d and self.current is None:
                self.other_id = d        # what to go back to when a lit device is tapped off
        except Exception:
            log.exception("sound refresh")
        finally:
            self.lock.release()
        self._emit()

    def pick(self, key):
        if self.busy:
            return
        self.busy, self.failed = key, None
        self._emit()
        threading.Thread(target=self._pick, args=(key,), daemon=True).start()

    def _pick(self, key):
        ok = False
        with self.lock:
            try:
                comtypes.CoInitialize()
                outs = find_outputs()
                if key == self.current:
                    # tap the lit one again, sound goes back to what played before,
                    # for example the wired USB headphones (Marcus Dec 4)
                    others = other_active()
                    back = self.other_id if self.other_id in others else (others[0] if others else None)
                    if back:
                        set_default(back)
                        ok = default_id() == back
                        log.info("sound untoggle %s %s", key, "ok" if ok else "failed")
                        if ok:
                            key = None         # none of the four lit any more
                    else:
                        log.info("sound untoggle %s, nothing else plugged in", key)
                        ok = True              # nothing to go back to, stays lit, no error
                elif key in outs:
                    eid, state = outs[key]
                    if state != 1:
                        log.info("sound connect %s", key)
                        reconnect(eid)
                        end = time.time() + CONNECT_WAIT
                        while time.time() < end:
                            time.sleep(0.4)
                            o = find_outputs().get(key)
                            if o and o[1] == 1:
                                eid, state = o
                                break
                    if state == 1:
                        set_default(eid)
                        ok = default_id() == eid
                log.info("sound pick %s %s", key, "ok" if ok else "failed")
            except Exception:
                log.exception("sound pick %s", key)
            if ok:
                self.current = key
            else:
                self.failed, self.failed_at = key, time.time()
            self.busy = None
        self._emit()
