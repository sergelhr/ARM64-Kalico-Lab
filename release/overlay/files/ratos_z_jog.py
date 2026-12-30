# SPDX-License-Identifier: GPL-3.0-or-later
"""Three Z screws, one native Kalico trapq. Commissioning ONLY, never homed."""
import math
from klippy import stepper
from . import force_move

NAMES = tuple("ratos_z_jog z" + str(i) for i in range(3))
MAX_JOG = 0.25
MAX_OFFSET = 0.5
MAX_TOTAL = 2.0
SPEED = 0.5
ACCEL = 2.0


class JogLimits:
    def __init__(self):
        self.offset = 0.0
        self.total = 0.0

    def target(self, distance):
        if not math.isfinite(distance) or not 0.05 <= abs(distance) <= MAX_JOG:
            raise ValueError("Request 0.05 to 0.25 mm, signed")
        target = self.offset + distance
        if abs(target) > MAX_OFFSET + 1e-9 or self.total + abs(distance) > MAX_TOTAL + 1e-9:
            raise ValueError("Relative commissioning travel limit reached")
        return target


class ZGroup:
    def __init__(self, config):
        self.printer = p = config.get_printer()
        if set(s.get_name() for s in config.get_prefix_sections("ratos_z_jog ")) != set(NAMES):
            raise config.error("Exactly three Z motors required")
        self.steppers = [p.load_object(config, name) for name in NAMES]
        self.queue = p.load_object(config, "motion_queuing")
        self.trapq = self.queue.allocate_trapq()
        self.append = self.queue.lookup_trapq_append()
        for motor in self.steppers:
            motor.setup_itersolve("cartesian_stepper_alloc", b"x")
            motor.set_trapq(self.trapq)
        self.limits = JogLimits()
        self.armed = False
        self.used = False
        self.busy = False
        self.enable = p.lookup_object("stepper_enable")
        for name in NAMES:
            self.enable.lookup_enable(name).register_state_callback(self.enable_changed)
        p.register_event_handler("klippy:shutdown", self.invalidate)
        p.register_event_handler("klippy:ready", self.block_standard_motion)
        p.register_event_handler("stepper_enable:motor_off", self.invalidate)
        gcode = p.lookup_object("gcode")
        # No diagnostic single-motor motion or enable changes in this profile.
        for command in ("STEPPER_BUZZ", "SET_STEPPER_ENABLE"):
            gcode.register_command(command, None)
            gcode.register_command(command, self.blocked)
        gcode.register_command("RATOS_Z_ARM", self.arm)
        gcode.register_command("RATOS_Z_JOG", self.jog)
        gcode.register_command("RATOS_Z_STATUS", self.status)

    def block_standard_motion(self):
        gcode = self.printer.lookup_object("gcode")
        for command in ("G0", "G1", "G28"):
            gcode.register_command(command, None)
            gcode.register_command(command, self.blocked)

    def blocked(self, gcmd):
        raise gcmd.error("Only RATOS_Z_JOG group motion is available in Z commissioning")

    def invalidate(self, *args):
        self.armed = False
        self.used = True

    def enable_changed(self, print_time, is_enable):
        if not is_enable and self.armed:
            self.invalidate()

    def arm(self, gcmd):
        if gcmd.get_int("CONFIRM", 0) != 1 or self.used or self.busy:
            raise gcmd.error("Confirm wiring, safe bed clearance and heater isolation; arm once per restart")
        self.used = True
        toolhead = self.printer.lookup_object("toolhead")
        # Establish only a RELATIVE reference, with no homing claim.
        toolhead.flush_step_generation()
        for motor in self.steppers:
            motor.set_position((0., 0., 0.))
        self.enable.set_motors_enable(NAMES, True)
        toolhead.dwell(0.1)
        toolhead.wait_moves()
        self.armed = True
        gcmd.respond_info("Three Z motors armed; relative reference 0. No homing.")

    def jog(self, gcmd):
        if not self.armed or self.busy or not all(self.enable.lookup_enable(n).is_motor_enabled() for n in NAMES):
            self.invalidate()
            raise gcmd.error("Z group not armed; no movement")
        distance = gcmd.get_float("DISTANCE")
        try:
            target = self.limits.target(distance)
        except ValueError as exc:
            raise gcmd.error(str(exc))
        self.busy = True
        try:
            toolhead = self.printer.lookup_object("toolhead")
            start = toolhead.get_last_move_time()
            direction, ramp, cruise, velocity = force_move.calc_move_time(distance, SPEED, ACCEL)
            # All three stepper solvers listen to the SAME absolute time and trapq.
            self.append(self.trapq, start, ramp, cruise, ramp,
                        self.limits.offset, 0., 0., direction, 0., 0., 0., velocity, ACCEL)
            duration = ramp + cruise + ramp
            self.queue.note_mcu_movequeue_activity(start + duration)
            toolhead.dwell(duration)
            toolhead.wait_moves()
            self.limits.offset = target
            self.limits.total += abs(distance)
        except Exception:
            self.invalidate()
            raise
        finally:
            self.busy = False
        self.status(gcmd)

    def status(self, gcmd):
        gcmd.respond_info("Z commissioning: armed=%s; commanded relative offset=%.3f mm; total=%.3f mm; NOT HOMED"
                          % (self.armed, self.limits.offset, self.limits.total))

    def get_status(self, eventtime):
        return {"armed": self.armed, "commanded_relative_mm": self.limits.offset,
                "total_commanded_mm": self.limits.total, "homed": False}


def load_config(config):
    return ZGroup(config)


def load_config_prefix(config):
    if config.get_name() not in NAMES:
        raise config.error("Unknown Z group motor")
    return stepper.PrinterStepper(config)
