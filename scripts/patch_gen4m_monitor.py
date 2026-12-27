import os, sys

gen4m = sys.argv[1]

# 1. gl_cfg80211.c: add monitor switch in mtk_cfg_change_iface, mtk_cfg_set_monitor_channel, and wlanInjectRaw80211Frame
cfg_path = os.path.join(gen4m, "os/linux/gl_cfg80211.c")
cfg = open(cfg_path).read()

if "#include <net/ieee80211_radiotap.h>" not in cfg:
    cfg = "#include <net/ieee80211_radiotap.h>\n" + cfg

mon_change_hook = '''\tif (ndev->ieee80211_ptr->iftype == type) {
\t\tDBGLOG(REQ, INFO, "ndev type is not changed (%d)\\n", type);
\t\treturn 0;
\t}

\tif (type == NL80211_IFTYPE_MONITOR) {
\t\tstruct PARAM_CUSTOM_MONITOR_SET_STRUCT rMon;
\t\tuint32_t u4BufLen = 0;
\t\tkalMemZero(&rMon, sizeof(rMon));
\t\trMon.ucEnable = 1;
\t\trMon.ucBand = BAND_2G4;
\t\trMon.ucPriChannel = 6;
\t\trMon.ucSco = CHNL_EXT_SCN;
\t\trMon.ucChannelWidth = CW_20_40MHZ;
\t\tkalIoctl(prGlueInfo, wlanoidSetMonitor, &rMon, sizeof(rMon),
\t\t\t FALSE, FALSE, TRUE, &u4BufLen);
\t\tndev->type = ARPHRD_IEEE80211_RADIOTAP;
\t\tndev->ieee80211_ptr->iftype = NL80211_IFTYPE_MONITOR;
\t\tnetif_carrier_on(ndev);
\t\tnetif_tx_start_all_queues(ndev);
\t\treturn 0;
\t} else if (ndev->ieee80211_ptr->iftype == NL80211_IFTYPE_MONITOR) {
\t\tstruct PARAM_CUSTOM_MONITOR_SET_STRUCT rMon;
\t\tuint32_t u4BufLen = 0;
\t\tkalMemZero(&rMon, sizeof(rMon));
\t\trMon.ucEnable = 0;
\t\tkalIoctl(prGlueInfo, wlanoidSetMonitor, &rMon, sizeof(rMon),
\t\t\t FALSE, FALSE, TRUE, &u4BufLen);
\t\tndev->type = ARPHRD_ETHER;
\t\tndev->ieee80211_ptr->iftype = NL80211_IFTYPE_STATION;
\t\tif (type == NL80211_IFTYPE_STATION)
\t\t\treturn 0;
\t}'''

old_change_anchor = '''\tif (ndev->ieee80211_ptr->iftype == type) {
\t\tDBGLOG(REQ, INFO, "ndev type is not changed (%d)\\n", type);
\t\treturn 0;
\t}'''
assert old_change_anchor in cfg, "mtk_cfg_change_iface anchor not found"
cfg = cfg.replace(old_change_anchor, mon_change_hook, 1)

mon_funcs = '''
extern uint8_t g_ucMonChannel;

int mtk_cfg_set_monitor_channel(struct wiphy *wiphy,
\t\t\t\tstruct cfg80211_chan_def *chandef)
{
\tstruct GLUE_INFO *prGlueInfo = NULL;
\tstruct PARAM_CUSTOM_MONITOR_SET_STRUCT rMon;
\tuint32_t u4BufLen = 0;
\tint ch;

\tWIPHY_PRIV(wiphy, prGlueInfo);
\tif (!prGlueInfo || !prGlueInfo->u4ReadyFlag || !chandef || !chandef->chan)
\t\treturn -EINVAL;

\tch = ieee80211_frequency_to_channel(chandef->chan->center_freq);
\tif (ch <= 0)
\t\treturn -EINVAL;

\tkalMemZero(&rMon, sizeof(rMon));
\trMon.ucEnable = 1;
\trMon.ucBand = (ch <= 14) ? BAND_2G4 : BAND_5G;
\trMon.ucPriChannel = (uint8_t)ch;
\trMon.ucSco = CHNL_EXT_SCN;
\trMon.ucChannelWidth = CW_20_40MHZ;
\tif (chandef->width == NL80211_CHAN_WIDTH_40) {
\t\trMon.ucSco = (chandef->center_freq1 > chandef->chan->center_freq) ?
\t\t\tCHNL_EXT_SCA : CHNL_EXT_SCB;
\t} else if (chandef->width == NL80211_CHAN_WIDTH_80) {
\t\trMon.ucChannelWidth = CW_80MHZ;
\t}

\tkalIoctl(prGlueInfo, wlanoidSetMonitor, &rMon, sizeof(rMon),
\t\t FALSE, FALSE, TRUE, &u4BufLen);
\treturn 0;
}

int wlanInjectRaw80211Frame(struct GLUE_INFO *prGlueInfo, struct net_device *prDev,
\t\t\t   struct sk_buff *prSkb)
{
\tstruct ieee80211_radiotap_header *rtap;
\tstruct MSDU_INFO *prMgmtFrame;
\tstruct sk_buff *prTxSkb;
\tuint8_t *frame;
\tuint16_t rtap_len;
\tsize_t frame_len;
\tuint32_t u4HdrLen, u4TxHeadRoomSize;

\tif (!prGlueInfo || !prGlueInfo->prAdapter || !prGlueInfo->prAdapter->chip_info || !prSkb)
\t\treturn -EINVAL;
\tif (test_bit(GLUE_FLAG_HALT_BIT, &prGlueInfo->ulFlag) || !prGlueInfo->prMonDevHandler)
\t\treturn -ENETDOWN;
\tif (prSkb->len < sizeof(*rtap))
\t\treturn -EINVAL;

\trtap = (struct ieee80211_radiotap_header *)prSkb->data;
\trtap_len = le16_to_cpu(rtap->it_len);
\tif (rtap_len < sizeof(*rtap) || prSkb->len <= rtap_len + 10)
\t\treturn -EINVAL;

\tframe = prSkb->data + rtap_len;
\tframe_len = prSkb->len - rtap_len;

\tu4TxHeadRoomSize = NIC_TX_DESC_AND_PADDING_LENGTH +
\t\tprGlueInfo->prAdapter->chip_info->txd_append_size;

\tprTxSkb = dev_alloc_skb(u4TxHeadRoomSize + frame_len);
\tif (!prTxSkb)
\t\treturn -ENOMEM;

\tskb_reserve(prTxSkb, u4TxHeadRoomSize);
\tkalMemCopy(skb_put(prTxSkb, frame_len), frame, frame_len);
\tprTxSkb->dev = prDev;
\tskb_set_queue_mapping(prTxSkb, 0);
\tGLUE_SET_PKT_BSS_IDX(prTxSkb, AIS_DEFAULT_INDEX);

\tprMgmtFrame = cnmPktAlloc(prGlueInfo->prAdapter, 0);
\tif (!prMgmtFrame) {
\t\tdev_kfree_skb(prTxSkb);
\t\treturn -ENOMEM;
\t}

\tprMgmtFrame->prPacket = (void *)prTxSkb;
\tu4HdrLen = (frame_len >= WLAN_MAC_MGMT_HEADER_LEN) ?
\t\tWLAN_MAC_MGMT_HEADER_LEN : (uint32_t)frame_len;

\tTX_SET_MMPDU(prGlueInfo->prAdapter,
\t\t     prMgmtFrame,
\t\t     AIS_DEFAULT_INDEX,
\t\t     STA_REC_INDEX_BMCAST,
\t\t     u4HdrLen,
\t\t     (uint16_t)frame_len,
\t\t     NULL,
\t\t     MSDU_RATE_MODE_AUTO);

\tprMgmtFrame->eSrc = TX_PACKET_OS;
\tnicTxSetPktFixedRateOption(prGlueInfo->prAdapter, prMgmtFrame,
\t\t\t\t    (g_ucMonChannel > 14) ? RATE_OFDM_6M : RATE_CCK_1M_LONG,
\t\t\t\t    FIX_BW_NO_FIXED, FALSE, FALSE);
\tnicTxConfigPktControlFlag(prMgmtFrame, MSDU_CONTROL_FLAG_FORCE_TX, TRUE);
\tGLUE_INC_REF_CNT(prGlueInfo->i4TxPendingFrameNum);
\tGLUE_INC_REF_CNT(prGlueInfo->ai4TxPendingFrameNumPerQueue[AIS_DEFAULT_INDEX][0]);
\tnicTxEnqueueMsdu(prGlueInfo->prAdapter, prMgmtFrame);
\treturn 0;
}
'''
cfg = cfg + "\n" + mon_funcs
open(cfg_path, "w").write(cfg)

# 2. gl_init.c: expose NL80211_IFTYPE_MONITOR, wire .set_monitor_channel, and handle radiotap TX injection
init_path = os.path.join(gen4m, "os/linux/gl_init.c")
init = open(init_path).read()

decls = '''uint8_t g_ucMonChannel = 0;

int mtk_cfg_set_monitor_channel(struct wiphy *wiphy, struct cfg80211_chan_def *chandef);
int wlanInjectRaw80211Frame(struct GLUE_INFO *prGlueInfo, struct net_device *prDev, struct sk_buff *prSkb);
'''
lines = init.splitlines(keepends=True)
depth = 0
last_unconditional_include_idx = None
for i, line in enumerate(lines):
    stripped = line.strip()
    if stripped.startswith("#if"):
        depth += 1
    elif stripped.startswith("#endif"):
        depth = max(0, depth - 1)
    elif stripped.startswith("#include") and depth == 0:
        last_unconditional_include_idx = i
assert last_unconditional_include_idx is not None, "no unconditional #include found in gl_init.c"
init = "".join(lines[:last_unconditional_include_idx + 1]) + decls + "".join(lines[last_unconditional_include_idx + 1:])

init = init.replace(
    "\t.flush_pmksa = mtk_cfg_flush_pmksa,",
    "\t.flush_pmksa = mtk_cfg_flush_pmksa,\n\t.set_monitor_channel = mtk_cfg_set_monitor_channel,",
    1
)

init = init.replace(
    "\t\t\t\t    BIT(NL80211_IFTYPE_STATION);",
    "\t\t\t\t    BIT(NL80211_IFTYPE_STATION) |\n\t\t\t\t    BIT(NL80211_IFTYPE_MONITOR);",
    1
)

xmit_hook = '''\tASSERT(prSkb);
\tASSERT(prDev);
\tASSERT(prGlueInfo);

\tif (prDev->type == ARPHRD_IEEE80211_RADIOTAP) {
\t\twlanInjectRaw80211Frame(prGlueInfo, prDev, prSkb);
\t\tdev_kfree_skb(prSkb);
\t\treturn NETDEV_TX_OK;
\t}'''

old_xmit_anchor = '''\tASSERT(prSkb);
\tASSERT(prDev);
\tASSERT(prGlueInfo);'''
assert old_xmit_anchor in init, "wlanHardStartXmit anchor not found"
init = init.replace(old_xmit_anchor, xmit_hook, 1)

init = init.replace(
    "static const struct net_device_ops wlan_mon_netdev_ops = {\n\t.ndo_open = wlanMonOpen,\n\t.ndo_stop = wlanMonStop,\n};",
    "static int wlanMonSetMacAddress(struct net_device *ndev, void *addr)\n{\n\tstruct sockaddr *sa = (struct sockaddr *)addr;\n\tCOPY_MAC_ADDR(ndev->dev_addr, sa->sa_data);\n\treturn 0;\n}\n\nstatic const struct net_device_ops wlan_mon_netdev_ops = {\n\t.ndo_open = wlanMonOpen,\n\t.ndo_stop = wlanMonStop,\n\t.ndo_start_xmit = wlanHardStartXmit,\n\t.ndo_set_mac_address = wlanMonSetMacAddress,\n};",
    1
)

# Enable TX on the monitor netdev: stock code leaves carrier off and TX
# queues stopped (capture-only by default). We need TX for injection.
old_carrier_off = "netif_carrier_off(prGlueInfo->prMonDevHandler);\n\t\tnetif_tx_stop_all_queues(prGlueInfo->prMonDevHandler);"
new_carrier_on = old_carrier_off + "\n\t\tprGlueInfo->prMonDevHandler->addr_len = ETH_ALEN;\n\t\tprGlueInfo->prMonDevHandler->dev_addr[0] = 0x02;\n\t\tprGlueInfo->prMonDevHandler->dev_addr[1] = 0x68;\n\t\tprGlueInfo->prMonDevHandler->dev_addr[2] = 0x21;\n\t\tprGlueInfo->prMonDevHandler->dev_addr[3] = 0x00;\n\t\tprGlueInfo->prMonDevHandler->dev_addr[4] = 0x00;\n\t\tprGlueInfo->prMonDevHandler->dev_addr[5] = 0x01;\n\t\tnetif_carrier_on(prGlueInfo->prMonDevHandler);\n\t\tnetif_tx_start_all_queues(prGlueInfo->prMonDevHandler);"
assert init.count(old_carrier_off) == 1, f'carrier-off anchor: expected 1 match, found {init.count(old_carrier_off)}'
init = init.replace(old_carrier_off, new_carrier_on, 1)
open(init_path, "w").write(init)
open(init_path, "w").write(init)

# 3. gl_kal.c: route captured radiotap RX packets to wlan0 if wlan0 is in ARPHRD_IEEE80211_RADIOTAP mode
kal_path = os.path.join(gen4m, "os/linux/gl_kal.c")
kal = open(kal_path).read()
if "prMonDevHandler" in kal:
    kal = kal.replace(
        "if (prGlueInfo->prMonDevHandler) {",
        "if (prGlueInfo->prDevHandler && prGlueInfo->prDevHandler->type == ARPHRD_IEEE80211_RADIOTAP) {\n\t\tprSkb->dev = prGlueInfo->prDevHandler;\n\t} else if (prGlueInfo->prMonDevHandler) {",
        1
    )
    open(kal_path, "w").write(kal)

# 4. gl_wext_priv.c: track active monitor channel for 2.4GHz vs 5GHz injection rate selection
wext_path = os.path.join(gen4m, "os/linux/gl_wext_priv.c")
wext = open(wext_path).read()
wext_anchor = "\t\tfgEnable = (ucEnable) ? TRUE : FALSE;"
wext_repl = "\t\tfgEnable = (ucEnable) ? TRUE : FALSE;\n\t\t{ extern uint8_t g_ucMonChannel; g_ucMonChannel = ucEnable ? ucPriChannel : 0; }"
assert wext_anchor in wext, "gl_wext_priv.c fgIsEnableMon anchor not found"
wext = wext.replace(wext_anchor, wext_repl, 1)
open(wext_path, "w").write(wext)

print("gen4m monitor + injection patch applied cleanly")
