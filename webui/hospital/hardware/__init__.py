"""Hardware abstraction layer.

Every module here wraps one physical device (motors, tracker, ultrasonic, LED,
buzzer, camera) behind a small class. Nothing above this layer touches GPIO
directly, which keeps the mission logic portable and unit-testable off the robot.
"""
