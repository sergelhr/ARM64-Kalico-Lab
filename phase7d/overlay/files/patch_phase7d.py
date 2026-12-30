#!/usr/bin/env python3
"""Hash-gated, host-only adaptive heat soak and resonance API compatibility."""
import ast
import hashlib
from pathlib import Path
import sys
from patch_phase7c import replace, replace_method, block_loader

SOURCE_HASHES={
 "beacon_adaptive_heat_soak.py":"a44dcc759dac3822ce87ce6319a70d4cd8ec361820c1c5d30bd602ab2d9fd7f2",
 "beacon_adaptive_heat_soak_model_training.csv":"f559357c8e3910cf37461b834100c4899b4be741691b324352fe99650b449506",
 "resonance_generator.py":"19d3cda53168e50844432d421f9314b2e4cb4142c5e2539deca1f72acf9e9184",
}

def heat(s):
    # The upstream model data is V-Core 4 evidence only, not a validated
    # thermal model of the owner's hybrid conversion.
    s=replace(s,"import time, logging, os, multiprocessing, traceback, pygam","import time, logging, os, multiprocessing, traceback, math, pygam")
    s=replace_method(s,"predict_threshold",'''\tdef predict_threshold(self, maximum_z_change_microns, period_seconds):
        # Linux target: explicit fork context; bounded, reactor-friendly worker.
        # Neither an offline prediction nor model training proves thermal stability.
        ctx = multiprocessing.get_context("fork")
        parent, child_conn = ctx.Pipe(duplex=False)
        def do():
            try:
                child_conn.send((False, self._do_predict_threshold(maximum_z_change_microns, period_seconds)))
            except Exception:
                child_conn.send((True, traceback.format_exc()))
            finally:
                child_conn.close()
        child = ctx.Process(target=do, daemon=True)
        try:
            child.start()
            child_conn.close()
            reactor = self.reactor
            deadline = reactor.monotonic() + 120.
            while not parent.poll():
                now = reactor.monotonic()
                if self.printer.is_shutdown() or now >= deadline or not child.is_alive():
                    raise self.printer.command_error("Adaptive heat soak prediction cancelled, timed out or worker exited")
                reactor.pause(now + .1)
            try:
                is_err, result = parent.recv()
            except EOFError as e:
                raise self.printer.command_error("Adaptive heat soak worker exited without a result") from e
            if is_err:
                raise self.printer.command_error("Error predicting adaptive heat soak threshold: %s" % (result,))
            if not math.isfinite(result) or result <= 0.:
                raise self.printer.command_error("Invalid adaptive heat soak threshold")
            return result
        finally:
            parent.close()
            child_conn.close()
            if child.pid is not None:
                child.join(timeout=.25)
                if child.is_alive():
                    child.terminate()
                    child.join(timeout=1.)
                if child.is_alive():
                    child.kill()
                    child.join()
'''.expandtabs(4).replace("    ", "\t").rstrip())
    # Replace the whole worker method using consistent tabs for every nested
    # indentation level; ast.parse below refuses mixed indentation.
    s=replace(s,"\t\tgam = self._get_model()\n\t\tz = float(z)\n\t\tp = float(p)", """\t\tz = float(z)
\t\tp = float(p)
\t\tif not (math.isfinite(z) and math.isfinite(p) and z > 0. and p > 0.):
\t\t\traise ValueError("Invalid thermal prediction inputs")
\t\tgam = self._get_model()""")
    s=replace(s,"\t\tt = float(prediction[0])","\t\tt = float(prediction[0])\n\t\tif not math.isfinite(t):\n\t\t\traise ValueError('Nonfinite heat soak prediction')")
    s=replace(s,"\t\tXp = data['period']","\t\tif not all(np.all(np.isfinite(data[key])) and np.all(data[key] > 0) for key in ('period', 'max_z_change', 'threshold')):\n\t\t\traise ValueError('Invalid heat soak model training data')\n\n\t\tXp = data['period']")
    # Some training values may be zero: actual pinned dataset is checked by tests.
    s=replace(s,"\t\t\teventtime = self.reactor.monotonic()\n\t\t\twhile i < self.samples_per_mean:", """\t\t\teventtime = self.reactor.monotonic()
\t\t\tdeadline = eventtime + max(10., self.samples_per_mean / 50.)
\t\t\twhile i < self.samples_per_mean:
\t\t\t\tif eventtime >= deadline:
\t\t\t\t\traise self.printer.command_error("Beacon heat soak sample timeout")""")
    s=replace(s,"\t\tmean_time = (first_sample_time + last_sample_time) / 2","\t\tif not (math.isfinite(first_sample_time) and math.isfinite(last_sample_time) and last_sample_time > first_sample_time):\n\t\t\traise self.printer.command_error('Invalid Beacon sampling timestamps')\n\t\tmean_time = (first_sample_time + last_sample_time) / 2")
    s=replace(s,"\t\tslope, intersect = np.polyfit(self._times, self._mean_distances, 1)","\t\tif not all(math.isfinite(x) for x in self._times + self._mean_distances) or any(b <= a for a, b in zip(self._times, self._times[1:])):\n\t\t\traise self.printer.command_error('Invalid Beacon Z rate window')\n\t\tslope, intersect = np.polyfit(self._times, self._mean_distances, 1)")
    s=replace(s,"\tdef add(self, value):\n","\tdef add(self, value):\n\t\tif not math.isfinite(value):\n\t\t\traise ValueError('Nonfinite heat soak sample')\n")
    s=replace(s,"\t\treturn (good_samples + bad_samples) / (last_sample_time - first_sample_time)","\t\tif not (math.isfinite(first_sample_time) and math.isfinite(last_sample_time) and last_sample_time > first_sample_time):\n\t\t\traise self.printer.command_error('Invalid Beacon sample timing')\n\t\treturn (good_samples + bad_samples) / (last_sample_time - first_sample_time)")
    s=replace(s,"\t\tthreshold_origin = \"forced\" if threshold is not None else \"predicted\"","\t\tif minimum_wait > maximum_wait:\n\t\t\traise gcmd.error('MINIMUM_WAIT exceeds MAXIMUM_WAIT')\n\t\tthreshold_origin = \"forced\" if threshold is not None else \"predicted\"")
    s=replace(s,"\t\t\t\t\t\tgcmd.respond_info(f\"Maximum wait time of {self._format_seconds(maximum_wait)} exceeded, wait completed.\")\n\t\t\t\t\t\treturn","\t\t\t\t\t\traise self.printer.command_error('Adaptive heat soak timed out without proving thermal stability')")
    return block_loader(s,"BeaconAdaptiveHeatSoak")

def resonance(s):
    s=replace(s,"from klippy.toolhead import ToolHead","import math\nfrom klippy.toolhead import ToolHead")
    start=s.index("    def run_test(self, axis, gcmd):")
    end=s.index("\nclass ResonanceGenerator:",start)
    s=s[:start]+'''    def fixed_sequence(self):
        freq, duration, factor = self.freq, self.time, self.accel_per_hz
        if not all(math.isfinite(v) for v in (freq, duration, factor)) or not (1. <= freq <= 300. and .1 <= duration <= 60. and factor > 0.):
            raise ValueError("Invalid fixed resonance parameters")
        cycles = int(duration * freq)
        if cycles < 1:
            raise ValueError("Duration shorter than one full oscillation")
        dt, accel = .25 / freq, factor * freq
        if not math.isfinite(accel):
            raise ValueError("Invalid resonance acceleration")
        return [((4 * i + j + 1) * dt, accel * sign, freq)
                for i in range(cycles) for j, sign in enumerate((1., -1., -1., 1.))]

    def run_test(self, axis, gcmd):
        toolhead = self.printer.lookup_object('toolhead')
        if not isinstance(toolhead, ToolHead):
            raise gcmd.error("Toolhead is not available")
        _require_homed(self.printer, toolhead, gcmd)
        try:
            sequence = self.fixed_sequence()
        except ValueError as exc:
            raise gcmd.error(str(exc))
        # Delegate native limit restoration and move sequencing to Kalico.
        self.executor.run_test(sequence, axis, gcmd)

def _require_homed(printer, toolhead, gcmd):
    status = toolhead.get_kinematics().get_status(printer.get_reactor().monotonic())
    if not set("xyz").issubset(set(status.get("homed_axes", ""))):
        raise gcmd.error("Resonance generation requires homed axes")

def _parse_axis(gcmd):
    raw = gcmd.get("AXIS")
    if raw is None:
        raise gcmd.error("AXIS is required")
    if raw.lower() not in ("x", "y"):
        try:
            values = [float(v) for v in raw.split(",")]
            if len(values) != 2 or not all(math.isfinite(v) for v in values):
                raise ValueError()
            norm = math.hypot(*values)
            if not math.isfinite(norm) or norm == 0.:
                raise ValueError()
            raw = "%.17g,%.17g" % (values[0]/norm, values[1]/norm)
        except ValueError:
            raise gcmd.error("Invalid resonance axis")
    return resonance_tester._parse_axis(gcmd, raw)

def _validate_sequence(sequence, gcmd):
    last = 0.
    if not sequence or len(sequence) > 2000000:
        raise gcmd.error("Invalid resonance sequence length")
    for t, accel, freq in sequence:
        if not all(math.isfinite(v) for v in (t, accel, freq)) or t <= last or accel == 0. or freq <= 0.:
            raise gcmd.error("Invalid resonance sequence")
        last = t

'''+s[end:]
    s=replace(s,"        self.accel_per_hz = tester_config.getfloat('accel_per_hz', 75., above=0.)","        self.accel_per_hz = tester_config.getfloat('accel_per_hz', 75., above=0.)\n        self.executor = resonance_tester.ResonanceTestExecutor(tester_config)")
    s=replace(s,"        self.generator.prepare_test(gcmd)","""        _require_homed(self.printer, toolhead, gcmd)
        self.generator.prepare_test(gcmd)
        vg = self.generator.vibration_generator
        if not all(math.isfinite(v) for v in (vg.freq_start, vg.freq_end, vg.test_accel_per_hz, vg.test_hz_per_sec,
                 self.generator.test_sweeping_accel, self.generator.test_sweeping_period)) or vg.test_hz_per_sec < .1 or (0. < self.generator.test_sweeping_period < .01):
            raise gcmd.error("Unsupported resonance sweep parameters in preview")""")
    s=replace(s,"            test_seq = self.generator.gen_test()\n            self.executor.run_test(test_seq, axis, gcmd)","            test_seq = self.generator.gen_test()\n            _validate_sequence(test_seq, gcmd)\n            self.executor.run_test(test_seq, axis, gcmd)")
    s=s.replace('resonance_tester._parse_axis(gcmd, gcmd.get("AXIS").lower())','_parse_axis(gcmd)')
    s=s.replace("self.gcode.run_script_from_command(\"_SYNC_GCODE_POSITION\")","gcmd.run_script(\"_SYNC_GCODE_POSITION\")")
    return block_loader(s,"ResonanceGenerator","    ")

def patch(root):
    root=Path(root)/"configuration/klippy"
    pending={}
    for filename,sha in SOURCE_HASHES.items():
        p=root/filename
        if not p.is_file() or p.is_symlink() or hashlib.sha256(p.read_bytes()).hexdigest()!=sha:
            raise RuntimeError(f"Unexpected source: {p}; no files changed")
        if filename.endswith(".py"):
            output=(heat if filename.startswith("beacon") else resonance)(p.read_text())
            ast.parse(output, filename=str(p))
            pending[p]=output
    for p,s in pending.items(): p.write_text(s)

if __name__=="__main__":
    patch(sys.argv[1])
