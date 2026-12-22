"""One Gazebo native Python client per OS process for prepared-server mode."""

import multiprocessing as mp
import os
import signal

from .environment_session import GazeboEpisode, signal_group
from .errors import DataUnavailableError, ReadTimeoutError


def _serve(pipe,spec,plugin,allow_test,pid_file,client_file,fault_log,environment_version):
    os.setsid()
    episode=None
    method="startup"
    try:
        # Shutdown can remove the worker directory before a spawned client starts.
        client_file.write_text(str(os.getpid()),encoding="ascii")
        episode=GazeboEpisode(spec,plugin,allow_sealed_test=allow_test,pid_file=pid_file,
                              fault_log=fault_log,environment_version=environment_version)
        pipe.send(("ok",(episode.partition,episode.hover,episode.detector_hover,
                         episode.hover_velocity,episode.startup_wall_s)))
        while True:
            method,args=pipe.recv()
            if method=="close":
                return
            result=getattr(episode,method)(*args)
            pipe.send(("ok",result))
    except (BrokenPipeError,EOFError,KeyboardInterrupt):
        pass
    except Exception as error:
        try:
            if episode is not None:
                episode.record_failure(method, error)
        finally:
            try:
                pipe.send(("error",f"{type(error).__name__}: {error}"))
            except (BrokenPipeError,EOFError,OSError):
                pass
    finally:
        if episode is not None:
            episode.close()
        client_file.unlink(missing_ok=True)
        pipe.close()


class RemoteEpisode:
    """Carry tick evidence over a pipe with no shared native-client threads."""

    def __init__(self,spec,plugin,*,allow_sealed_test=False,pid_file,fault_log=None,
                 environment_version="v2"):
        ctx=mp.get_context("spawn")
        own,peer=ctx.Pipe()
        self._pipe=own
        self._pid_file=pid_file
        self._client_file=pid_file.with_name(pid_file.name+".client")
        self._child=ctx.Process(target=_serve,
                                args=(peer,spec,plugin,allow_sealed_test,pid_file,self._client_file,fault_log,
                                      environment_version),
                                daemon=True)
        self._child.start()
        peer.close()
        try:
            values=self._result(19)
            (self.partition,self.hover,self.detector_hover,self.hover_velocity,self.startup_wall_s)=values
        except BaseException:
            self.close()
            raise

    def _result(self,seconds):
        try:
            if not self._pipe.poll(seconds):
                raise ReadTimeoutError("Gazebo client process did not reply before its deadline")
            status,body=self._pipe.recv()
        except ReadTimeoutError:
            raise
        except (EOFError,OSError) as error:
            raise DataUnavailableError("Gazebo client process closed its pipe") from error
        if status!="ok":
            raise DataUnavailableError(body)
        return body

    def _call(self,method,*args):
        try:
            self._pipe.send((method,args))
        except (EOFError,OSError) as error:
            raise DataUnavailableError("Gazebo client process rejected an IPC request") from error
        return self._result(15)

    def is_alive(self):
        return self._child.is_alive()

    def step(self,twist):
        return self._call("step",twist)

    def suspend_prepared(self):
        self._call("suspend_prepared")

    def resume_prepared(self):
        self._call("resume_prepared")

    def close(self):
        if self._child.is_alive():
            try:
                self._pipe.send(("close",()))
            except (OSError,EOFError):
                pass
        self._child.join(timeout=1)
        if self._child.is_alive():
            self._child.kill()
            self._child.join(timeout=2)
        if self._pid_file.is_file():
            try:
                pid=int(self._pid_file.read_text(encoding="ascii"))
            except (ValueError,FileNotFoundError):
                pass
            else:
                signal_group(pid,signal.SIGCONT)
                signal_group(pid,signal.SIGKILL)
            self._pid_file.unlink(missing_ok=True)
        self._client_file.unlink(missing_ok=True)
        self._pipe.close()
        self._child.close()
