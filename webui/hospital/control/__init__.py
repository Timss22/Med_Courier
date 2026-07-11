"""Control layer: line following, navigation, and the finite state machine.

These modules turn perceptions (tape position, features, obstacles) into motor
commands. Their decision logic is kept pure where possible so it unit-tests
without hardware.
"""
