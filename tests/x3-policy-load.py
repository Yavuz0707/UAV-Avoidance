#!/usr/bin/env python3
"""Synthetic CPU policy and optimizer timing. No rollout buffer is learned from."""

import argparse
import json
from multiprocessing.connection import Listener, wait
from pathlib import Path
import statistics
import struct
import time

import torch
from torch import nn

OBSERVATION = struct.Struct("20f")
ACTION = struct.Struct("4f")


class Workload(nn.Module):
    def __init__(self):
        super().__init__()
        self.trunk = nn.Sequential(nn.Linear(20, 64), nn.Tanh(), nn.Linear(64, 64), nn.Tanh())
        self.action = nn.Linear(64, 4)
        self.value = nn.Linear(64, 1)
        self.log_std = nn.Parameter(torch.zeros(4))

    def forward(self, observations):
        features = self.trunk(observations)
        return self.action(features), self.value(features).squeeze(-1)


def serve(model, address, count):
    batches, samples, times = 0, 0, []
    with Listener(address, family="AF_UNIX", backlog=count) as listener:
        # These are isolated simulator drivers with a persistent connection.
        clients = [listener.accept() for _ in range(count)]
        expected = count
        while clients:
            ready = wait(clients, timeout=30)
            if not ready:
                raise TimeoutError("No policy traffic for 30 seconds")
            deadline = time.monotonic() + 0.001
            while len(ready) < len(clients):
                additional = wait([client for client in clients if client not in ready],
                                  timeout=max(0, deadline-time.monotonic()))
                if not additional:
                    break
                ready.extend(additional)
            requests = []
            for client in ready:
                try:
                    requests.append((client, OBSERVATION.unpack(client.recv_bytes(OBSERVATION.size))))
                except EOFError:
                    clients.remove(client)
                    client.close()
            if requests:
                started = time.perf_counter()
                with torch.inference_mode():
                    means, _ = model(torch.tensor([obs for _, obs in requests], dtype=torch.float32))
                    bounded = (means.tanh() * 0.05).tolist()
                times.append(time.perf_counter()-started)
                batches += 1
                samples += len(requests)
                for (client, _), values in zip(requests, bounded, strict=True):
                    # This is a small workload command, with zero commanded Z.
                    client.send_bytes(ACTION.pack(values[0], values[1], 0., values[3]))
    return {"clients": expected, "inference_batches": batches, "inference_samples": samples,
            "mean_batch_size": samples/batches, "mean_cpu_inference_ms": 1000*statistics.fmean(times)}


def update_cost(model):
    torch.manual_seed(42)
    buffer = torch.randn(2048, 20)
    actions = torch.randn(2048, 4)
    advantages = torch.randn(2048)
    returns = torch.randn(2048)
    with torch.no_grad():
        mean, _ = model(buffer)
        old_logp = torch.distributions.Normal(mean, model.log_std.exp()).log_prob(actions).sum(-1)
    parameters = [p.detach().clone() for p in model.parameters()]
    optimizer = torch.optim.Adam(model.parameters(), lr=0)
    batch_ms = []
    for repetition in range(6):
        for start in range(0, 2048, 256):
            batch = slice(start, start+256)
            t0 = time.perf_counter()
            optimizer.zero_grad(set_to_none=True)
            mean, value = model(buffer[batch])
            distribution = torch.distributions.Normal(mean, model.log_std.exp())
            ratio = (distribution.log_prob(actions[batch]).sum(-1)-old_logp[batch]).exp()
            policy = torch.minimum(ratio * advantages[batch], ratio.clamp(.8, 1.2) * advantages[batch])
            loss = -policy.mean() + 0.5 * (value-returns[batch]).square().mean() - 0.01 * distribution.entropy().mean()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 0.5)
            optimizer.step()
            if repetition:
                batch_ms.append(1000*(time.perf_counter()-t0))
    assert all(torch.equal(before, after) for before, after in zip(parameters, model.parameters(), strict=True))
    return {"buffer_size": 2048, "minibatch_size": 256, "timed_minibatches": len(batch_ms),
            "median_minibatch_ms": statistics.median(batch_ms), "mean_minibatch_ms": statistics.fmean(batch_ms),
            "mean_10_epoch_buffer_seconds": statistics.fmean(batch_ms)*80/1000,
            "weights_changed": False, "raw_ms": batch_ms}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("serve", "update"))
    parser.add_argument("--address", default="/ipc/policy.sock")
    parser.add_argument("--clients", type=int, default=1)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    torch.set_num_threads(1)
    torch.manual_seed(42)
    model = Workload()
    report = serve(model.eval(), args.address, args.clients) if args.mode == "serve" else update_cost(model)
    with args.output.open("x") as output:
        json.dump(report, output, indent=2)
        output.write("\n")


if __name__ == "__main__":
    main()
