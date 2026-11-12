"""Explicit, inspectable cross-sensor features; no claim of fault diagnosis."""
from copy import deepcopy

FLOORS = {'motor_temperature': 1.0, 'current_per_rpm': 0.0001}
GROUP = {'motor_temperature': 'NTC', 'current_per_rpm': 'INA226'}


def enrich(row):
    result = deepcopy(row)
    f = result['features']
    if 'ambient_temperature' in f and 'temperature_above_ambient' in f:
        f['motor_temperature'] = f['ambient_temperature'] + f['temperature_above_ambient']
    # No division by zero or invented speed at rest. PWM/state still conditions this feature.
    if 'current_mean' in f and 'rpm_mean' in f:
        f['current_per_rpm'] = f['current_mean'] / max(abs(f['rpm_mean']), 10.0)
    return result


def explain(result):
    descriptions = {
        'temperature_above_ambient': 'Motor ile ortam arasındaki sıcaklık farkı referanstan sapıyor.',
        'ambient_temperature': 'Ortam sıcaklığı gözlenen çalışma aralığından sapıyor.',
        'motor_temperature': 'Motor sıcaklığı bu çalışma koşulunun referansından sapıyor.',
        'current_per_rpm': 'Çekilen akım ile ölçülen devir arasındaki ilişki referanstan sapıyor.',
        'current_mean': 'Akım bu PWM ve çalışma durumu için referanstan sapıyor.',
        'rpm_mean': 'Devir bu PWM ve çalışma durumu için referanstan sapıyor.',
    }
    return [dict(item, description_tr=descriptions.get(item['feature'], 'Ölçüm referanstan sapıyor.'))
            for item in result.get('explanations', [])]
