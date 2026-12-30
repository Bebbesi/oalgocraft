## Server launcher concurrency fixes and optimizations

- Fixed `pipesDrained.Dispose()` race in `ServerProcessService.cs` and `CancellationTokenSource` dispose race in `DrakeWatchdogService.cs`.
- Optimized server launcher lifecycle management and ensured LF line endings on `start-server.sh`.
- Verified Release build (`0` warnings / `0` errors) and `96/96` `NeoForgeServerManager.Tests`.
