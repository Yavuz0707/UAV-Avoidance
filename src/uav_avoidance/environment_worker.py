"""Private multiprocessing worker for a Gazebo Gymnasium instance."""

from dataclasses import replace

from .environment import SimulationFault, UAVAvoidanceEnv


def run_worker(pipe,config,pid_file,preparation_slots):
    # The vector parent owns the run-level threshold across all workers.
    env=UAVAvoidanceEnv(replace(config,fault_fraction_limit=1.0),pid_file=pid_file,preparation_slots=preparation_slots)
    try:
        while True:
            op,args=pipe.recv()
            if op=="close":
                return
            try:
                data=dispatch(env,op,args)
            except SimulationFault as error:
                pipe.send(("sim_error",str(error)))
            except Exception as error:
                pipe.send(("error",(type(error).__name__,str(error))))
            else:
                pipe.send(("ok",data))
    except (EOFError,BrokenPipeError):
        pass
    finally:
        env.close()
        pipe.close()


def dispatch(env,op,args):
    if op=="reset":
        prepare_seed=args.pop("prepare_seed",None)
        prepare_options=args.pop("prepare_options",None)
        obs,info=env.reset(**args)
        env.prepare_next(seed=prepare_seed,options=prepare_options)
        return obs,info,env.last_metrics.copy()
    if op=="step":
        action,reset_seed,prepare_seed,reset_options=args
        obs,reward,terminated,truncated,info=env.step(action)
        done=terminated or truncated
        metrics=env.last_metrics.copy()
        info["TimeLimit.truncated"]=bool(truncated and not terminated)
        reset_info=None
        if done:
            info["terminal_observation"]=obs
            try:
                obs,reset_info=env.reset(seed=reset_seed,options=reset_options)
                metrics.update(env.last_metrics)
                env.prepare_next(seed=prepare_seed,options=reset_options)
            except SimulationFault as error:
                info["reset_sim_fault"]=str(error)
        return obs,reward,done,info,reset_info,metrics
    if op=="get_attr":
        return getattr(env,args)
    if op=="has_attr":
        return hasattr(env,args)
    if op=="set_attr":
        name,value=args
        setattr(env,name,value)
        return None
    if op=="env_method":
        name,positional,keywords=args
        return getattr(env,name)(*positional,**keywords)
    if op=="is_wrapped":
        return False
    raise ValueError(f"Unsupported worker operation {op}")
