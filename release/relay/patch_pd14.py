#!/usr/bin/env python3
"""Strict, reusable Manta-only PD14 compiler, broker and firmware panel patch."""
import pathlib,sys
b=pathlib.Path(sys.argv[1]); orig=b/'original'; patched=b/'patched'
def once(s,a,c):
    if s.count(a)!=1: raise ValueError('Unexpected source anchor: '+a[:100])
    return s.replace(a,c,1)
s=(orig/'compile-firmware.sh').read_text()
s=once(s, '''        # The user's no-relay build must not set PD14 during firmware startup.
        sed -i 's/^CONFIG_INITIAL_PINS="PD14"$/CONFIG_INITIAL_PINS=""/' .config''', '''        # Restore the pinned upstream Manta PS-ON startup value, only for this board.
        grep -Fxq 'CONFIG_INITIAL_PINS="PD14"' .config''')
(patched/'compile-firmware.sh').write_text(s)
s=(orig/'firmware-check.py').read_text()
s=once(s,'vals.get("CONFIG_INITIAL_PINS","")==""','vals.get("CONFIG_INITIAL_PINS","")==("PD14" if board=="btt-manta-m8p-20" else "")')
s=once(s,'    require(d.get("commands") and d.get("responses"), "Missing dictionary")','''    require(d["config"].get("INITIAL_PINS", "")==("PD14" if board=="btt-manta-m8p-20" else ""), "Wrong dictionary startup pins")
    require(d.get("commands") and d.get("responses"), "Missing dictionary")''')
s=once(s,'initial_pins="",hardware_tested=False','initial_pins="PD14" if board=="btt-manta-m8p-20" else "",hardware_tested=False')
(patched/'firmware-check.py').write_text(s)
s=(orig/'o2s-broker.py').read_text()
s=once(s,'    require(d["config"].get("INITIAL_PINS", "") == "", "Candidate declares startup pins; relay-free firmware required")','''    # Opt-in pinned upstream Manta startup setting; no other startup pins allowed.
    expected_pins = "PD14" if board == "btt-manta-m8p-20" else ""
    require(d["config"].get("INITIAL_PINS", "") == expected_pins, "Unexpected startup pins for selected board")
    # Revalidate resolved config and binary/metadata before USB access.
    if board == "btt-manta-m8p-20":
        config = policy.read_file(board, "firmware.config", pi_uid, 128, 64*1024)
        import importlib.util
        spec = importlib.util.spec_from_file_location("ratos_firmware_check", Path(__file__).parent / "firmware-check.py")
        check = importlib.util.module_from_spec(spec); spec.loader.exec_module(check)
        with tempfile.TemporaryDirectory(prefix="ratos-pd14-config-") as temp:
            cfg = Path(temp) / "firmware.config"; cfg.write_bytes(config)
            check.config(board, cfg)''')
(patched/'o2s-broker.py').write_text(s)
s=(orig/'flash.tsx').read_text()
old='Compile for the selected board with USB and no relay startup pin. Compilation does not touch hardware.'
cat='Compiles the pinned Kalico source using the selected RatOS board profile. No hardware connection is needed.'
if old in s:
    s=once(s, '<p>'+old+'</p>', '''<p>{firmwareBoard === 'btt-manta-m8p-20' ? 'Manta startup profile: PD14 restored from pinned RatOS. Compile a new candidate before flashing.' : 'Compile the selected board with no relay startup pin.'} Compilation does not touch hardware.</p>''')
elif cat in s:
    s=once(s, '<p>'+cat+'</p>', '''<p>{firmwareBoard === 'btt-manta-m8p-20' ? 'Manta startup profile: PD14 restored from pinned RatOS. Compile a new candidate before flashing.' : 'Compiles the pinned Kalico source using the selected RatOS board profile.'} No hardware connection is needed.</p>''')
else: raise ValueError('Unknown wizard firmware panel')
confirm='Klipper is stopped, the selected board is connected normally, and heaters, motors and relay signal are electrically isolated.'
# Existing releases use slightly different labels; only extend if exact anchor is present.
if confirm in s:
    s=once(s,confirm,confirm+' Power remains stable even during MCU reset and DFU.')
(patched/'flash.tsx').write_text(s)
