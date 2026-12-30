# Run user defined actions in place of a normal G28 homing command.
# Copyright (C) 2018 Kevin O'Connor <kevin@koconnor.net>
# Modified by Mikkel Schmidt <mikkel.schmidt@gmail.com>
# RatOS-Kalico Phase 10D: real homing state and mode-safe clearance.
# This file may be distributed under the terms of the GNU GPLv3 license.

import math


class RatOSHoming:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.z_hop = config.getfloat('z_hop', 0., minval=0.)
        self.z_hop_speed = config.getfloat('z_hop_speed', 15., above=0.)
        if not math.isfinite(self.z_hop) or not math.isfinite(self.z_hop_speed):
            raise self.printer.config_error('Nonfinite RatOS Z hop')
        self.axes = config.get('axes', 'XYZ').upper()
        self.template = self.printer.load_object(config, 'gcode_macro').load_template(config, 'gcode')
        self.in_script = False
        self.printer.load_object(config, 'homing')
        self.gcode = self.printer.lookup_object('gcode')
        self.prev_G28 = self.gcode.register_command('G28', None)
        self.gcode.register_command('G28', self.cmd_G28)
        self.gcode.register_command('RATOS_Z_HOP', self.cmd_RATOS_Z_HOP,
            desc='Lift referenced Z in the current positioning mode')
        self.gcode.register_command('RATOS_BEACON_INITIAL_CALIBRATION',
            self.cmd_RATOS_BEACON_INITIAL_CALIBRATION,
            desc='Run the RatOS initial Beacon calibration preserving G90/G91')

    def _mode(self):
        move = self.printer.lookup_object('gcode_move')
        now = self.printer.get_reactor().monotonic()
        return move, move.get_status(now)['absolute_coordinates']

    @staticmethod
    def _restore_mode(move, absolute, gcmd):
        # Native mode handlers only change the mode flag, not position,
        # homing state, offsets, extrusion mode, or the movement queue.
        (move.cmd_G90 if absolute else move.cmd_G91)(gcmd)

    def _raise_z(self, gcmd, relative=False, before_homing=False):
        if self.z_hop == 0.:
            return
        toolhead = self.printer.lookup_object('toolhead')
        now = self.printer.get_reactor().monotonic()
        status = toolhead.get_kinematics().get_status(now)
        if 'z' not in status['homed_axes']:
            if before_homing:
                # A genuine first homing is allowed; an unreferenced hop is not.
                # The operator must establish mechanical clearance before XY
                # homing. Never set_position, force_move or mark Z referenced.
                gcmd.respond_info('RatOS: Z not homed; pre-hop skipped. Physical clearance required before first homing.')
                return
            raise gcmd.error('RatOS Z hop requires a referenced Z axis')
        z = toolhead.get_position()[2]
        lower, upper = status['axis_minimum'][2], status['axis_maximum'][2]
        target = z + self.z_hop if relative else max(z, self.z_hop)
        if not all(math.isfinite(v) for v in (z, lower, upper, target)):
            raise gcmd.error('Nonfinite Z hop position')
        if not lower <= z <= upper or not lower <= target <= upper:
            raise gcmd.error('RatOS Z hop exceeds configured Z travel')
        if target > z:
            # Native kinematics still checks travel. manual_move synchronizes
            # gcode_move via toolhead:manual_move and does not change G90/G91.
            # Clearance is expressed in machine Z, independent of G92/offsets.
            toolhead.manual_move([None, None, target], self.z_hop_speed)

    def cmd_RATOS_Z_HOP(self, gcmd):
        _, absolute = self._mode()
        self._raise_z(gcmd, relative=not absolute)

    def cmd_RATOS_BEACON_INITIAL_CALIBRATION(self, gcmd):
        # The public macro forwards its raw params to this wrapper. Its
        # private body retains the pinned Beacon Contact calibration sequence.
        if self.printer.lookup_object('beacon', None) is None:
            raise gcmd.error('Beacon is not configured')
        move, absolute = self._mode()
        try:
            gcmd.run_script('_RATOS_BEACON_INITIAL_CALIBRATION ' + gcmd.get_raw_command_parameters())
        finally:
            self._restore_mode(move, absolute, gcmd)

    def _clear_unhomed_mesh(self, gcmd):
        # An active mesh transform can introduce a Z component even during
        # an XY-only move. Native motion refuses that when Z is unreferenced.
        # Clear only the active transform, never the saved profile or model.
        toolhead = self.printer.lookup_object('toolhead')
        now = self.printer.get_reactor().monotonic()
        status = toolhead.get_kinematics().get_status(now)
        if 'z' in status['homed_axes']:
            return
        bed_mesh = self.printer.lookup_object('bed_mesh', None)
        if bed_mesh is not None and bed_mesh.z_mesh is not None:
            bed_mesh.set_mesh(None)  # Native BED_MESH_CLEAR; no motor movement.
            gcmd.respond_info('RatOS: active bed mesh cleared before unreferenced Z homing; saved profiles retained.')

    def cmd_G28(self, gcmd):
        if self.in_script:
            # Only the native real homing handler performs referencing.
            self.prev_G28(gcmd)
            return
        move, absolute = self._mode()
        try:
            self._clear_unhomed_mesh(gcmd)
            self._raise_z(gcmd, before_homing=True)
            no_axis = not any(gcmd.get(axis, None) is not None for axis in 'XYZ')
            override = no_axis or any(gcmd.get(axis, None) is not None for axis in self.axes)
            if not override:
                self.prev_G28(gcmd)
                return
            context = self.template.create_template_context()
            context['params'] = gcmd.get_command_parameters()
            context['rawparams'] = gcmd.get_raw_command_parameters()
            try:
                self.in_script = True
                self.template.run_gcode(gcmd, context)
            finally:
                self.in_script = False
        except Exception as e:
            bed_mesh = self.printer.lookup_object('bed_mesh', None)
            if bed_mesh is not None and bed_mesh.z_mesh is not None:
                raise self.printer.command_error(f'Homing may not be possible when a bed mesh is loaded. Clear the bed mesh and try again. {e}') from e
            raise
        finally:
            self._restore_mode(move, absolute, gcmd)


def load_config(config):
    return RatOSHoming(config)
