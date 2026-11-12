"""Command-only transition context; never inferred from fault-like sensor values."""
def transition_context(commands,start_us,end_us):
    # commands are (applied device microseconds, signed PWM percent).
    commands=sorted(commands)
    relevant=[]
    for i,(stamp,pwm) in enumerate(commands):
        if not start_us-10000000<stamp<end_us:continue
        previous=commands[i-1][1] if i else None
        if previous is None:kind='unknown'
        elif previous==0 and pwm>0:kind='startup'
        elif previous>0 and pwm==0:kind='stop'
        elif pwm>previous:kind='acceleration'
        elif pwm<previous:kind='deceleration'
        else:continue
        relevant.append(kind)
    kinds=set(relevant)
    if not kinds:return 'unknown'
    if 'startup' in kinds and kinds<= {'startup','acceleration'}:return 'startup'
    if 'stop' in kinds and kinds<= {'stop','deceleration'}:return 'stop'
    if len(kinds)==1:return relevant[-1]
    return 'mixed'
