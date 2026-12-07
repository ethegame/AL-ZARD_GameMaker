using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Security.Cryptography;

namespace GameMaker.Services;

// 큰 파일 하나 받기 (그림 도구 ComfyInstaller · 게임 엔진 GodotInstaller 공용, 2026-12-07 ComfyInstaller 에서 뺌).
// 받으면서 해시를 같이 셈 → 기대값과 다르면 실패. 60초 동안 한 바이트도 안 오면 실패. 진행은 300ms 마다 (글, 0~100 | -1)
public static class Downloader
{
    private static readonly TimeSpan StallTimeout = TimeSpan.FromSeconds(60);
    private static readonly TimeSpan ReportInterval = TimeSpan.FromMilliseconds(300);

    // expectedHash = 소문자 16진 (null = 대조 안 함), algorithm = SHA256 · SHA512
    public static async Task DownloadAsync(HttpClient http, string url, string path, long expectedSize, HashAlgorithmName algorithm, string? expectedHash,
        string label, Action<string, double> report, CancellationToken cancel)
    {
        using CancellationTokenSource stall = CancellationTokenSource.CreateLinkedTokenSource(cancel);
        stall.CancelAfter(StallTimeout);
        try
        {
            using HttpResponseMessage response = await http.GetAsync(url, HttpCompletionOption.ResponseHeadersRead, stall.Token);
            response.EnsureSuccessStatusCode();
            long total = response.Content.Headers.ContentLength ?? expectedSize;
            using IncrementalHash hash = IncrementalHash.CreateHash(algorithm);
            await using (Stream source = await response.Content.ReadAsStreamAsync(stall.Token))
            await using (FileStream target = new(path, FileMode.Create, FileAccess.Write, FileShare.None, 1 << 20, useAsync: true))
            {
                byte[] buffer = new byte[1 << 20];
                long received = 0;
                Stopwatch clock = Stopwatch.StartNew();
                TimeSpan nextReport = TimeSpan.Zero;
                while (true)
                {
                    stall.CancelAfter(StallTimeout);
                    int read = await source.ReadAsync(buffer, stall.Token);
                    if (0 == read)
                    {
                        break;
                    }

                    hash.AppendData(buffer, 0, read);
                    await target.WriteAsync(buffer.AsMemory(0, read), cancel);
                    received += read;
                    if (clock.Elapsed >= nextReport)
                    {
                        nextReport = clock.Elapsed + ReportInterval;
                        double percent = total > 0 ? 100.0 * received / total : -1;
                        string format = total > 0 && total < 100 * 1024 * 1024 ? "N1" : "N0"; // 작은 파일(7zr.exe 0.6MB)은 소수 한 자리
                        string amount = total > 0
                            ? $"{ToMb(received).ToString(format)} / {ToMb(total).ToString(format)} MB ({percent:0}%)"
                            : $"{ToMb(received).ToString(format)} MB";
                        report($"{label}… {amount}", percent);
                    }
                }

                if (expectedSize > 0 && received != expectedSize)
                {
                    throw new IOException($"받은 크기가 달라요 ({received:N0} / {expectedSize:N0} 바이트). 다시 눌러 주세요.");
                }
            }

            if (null != expectedHash)
            {
                string actual = Convert.ToHexString(hash.GetHashAndReset()).ToLowerInvariant();
                if (actual != expectedHash)
                {
                    throw new IOException($"받은 파일이 원본과 달라요 ({algorithm.Name} 불일치). 다시 눌러 주세요.");
                }
            }
        }
        catch (OperationCanceledException) when (false == cancel.IsCancellationRequested)
        {
            throw new IOException($"인터넷이 {StallTimeout.TotalSeconds:0}초 동안 멈춰서 받기를 그만뒀어요. 연결을 확인하고 다시 눌러 주세요.");
        }
    }

    private static double ToMb(long bytes)
    {
        return bytes / (1024.0 * 1024.0);
    }
}
