using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;

namespace GameMaker.Services;

// 웹 게임 폴더를 127.0.0.1 포트로 내주는 작은 정적 파일 서버.
// file:// 에서는 ES 모듈·fetch 가 막혀서 필요하다. [▶ 플레이] 를 누를 때 켜고 앱이 끝날 때 끈다.
// 게임 폴더 밖 경로·숨김 점 경로·링크 폴더는 거부한다 (읽기 전용 GET/HEAD 만).
// 자동 새로 고침: 게임 폴더 파일이 바뀌면 열린 탭이 다시 불러온다 — .html 응답에 /__gm/reload.js 를 끼우고,
// 그 스크립트가 /__gm/reload (SSE) 를 듣는다. 게임 폴더의 파일 자체는 건드리지 않는다.
public sealed class WebGameServer : IDisposable
{
    private const string ReloadEventsPath = "/__gm/reload";
    private const string ReloadScriptPath = "/__gm/reload.js";
    private static readonly byte[] ReloadScript =
        "(() => { if (!window.EventSource) { return; } const listen = () => { const es = new EventSource('/__gm/reload'); es.onmessage = () => location.reload(); es.onerror = () => { if (es.readyState === EventSource.CLOSED) { setTimeout(listen, 5000); } }; }; listen(); })();\n"u8.ToArray();
    private static readonly byte[] ReloadTag = "<script src=\"/__gm/reload.js\"></script>"u8.ToArray();
    private static readonly TimeSpan PingInterval = TimeSpan.FromSeconds(5); // 닫힌 탭의 연결을 늦어도 5초 안에 알아채 자리를 비운다

    private static readonly Dictionary<string, string> ContentTypes = new(StringComparer.OrdinalIgnoreCase)
    {
        [".html"] = "text/html; charset=utf-8",
        [".htm"] = "text/html; charset=utf-8",
        [".js"] = "text/javascript; charset=utf-8",
        [".mjs"] = "text/javascript; charset=utf-8",
        [".css"] = "text/css; charset=utf-8",
        [".json"] = "application/json; charset=utf-8",
        [".txt"] = "text/plain; charset=utf-8",
        [".svg"] = "image/svg+xml",
        [".png"] = "image/png",
        [".jpg"] = "image/jpeg",
        [".jpeg"] = "image/jpeg",
        [".gif"] = "image/gif",
        [".webp"] = "image/webp",
        [".ico"] = "image/x-icon",
        [".mp3"] = "audio/mpeg",
        [".ogg"] = "audio/ogg",
        [".wav"] = "audio/wav",
        [".woff"] = "font/woff",
        [".woff2"] = "font/woff2",
        [".wasm"] = "application/wasm",
    };

    private readonly object _lock = new();
    private HttpListener? _listener;
    private ReloadNotifier? _reload;
    private string _root = "";
    private int _port;

    // 프로젝트마다 정한 고정 포트 범위 — 브라우저 저장(localStorage·IndexedDB)은 출처(포트)별이라, 포트가 바뀌면 저장이 갈린다
    private const int PortBase = 49200;
    private const int PortCount = 800;
    private const int PortTries = 8;

    // true 면 고정 포트가 모두 사용 중이어서 임의 포트로 열렸다 (이번엔 브라우저 저장이 따로 보일 수 있음)
    public bool UsedFallbackPort { get; private set; }

    // 게임 폴더를 내주고 그 폴더의 주소(끝에 /)를 돌려줌. 같은 폴더면 서버를 다시 켜지 않는다
    public string Serve(string gameRoot, string projectId)
    {
        lock (_lock)
        {
            string full = Path.GetFullPath(gameRoot).TrimEnd(Path.DirectorySeparatorChar);
            if (null == _listener || false == string.Equals(full, _root, StringComparison.OrdinalIgnoreCase))
            {
                StopListener();
                _root = full;
                _port = StartListener(projectId);
            }

            return $"http://127.0.0.1:{_port}/";
        }
    }

    // 프로젝트 id 로 정한 포트부터 차례로 시도하고, 다 사용 중일 때만 임의 포트로 listener 를 켠다
    private int StartListener(string projectId)
    {
        UsedFallbackPort = false;
        int start = StablePortOffset(projectId);
        for (int i = 0; i < PortTries; i++)
        {
            int port = PortBase + (start + i) % PortCount;
            HttpListener? listener = TryStart(port);
            if (null != listener)
            {
                return Run(listener, port);
            }
        }

        UsedFallbackPort = true;
        for (int attempt = 0; ; attempt++)
        {
            int port = FindFreePort();
            HttpListener? listener = TryStart(port);
            if (null != listener)
            {
                return Run(listener, port);
            }

            if (attempt >= 5)
            {
                throw new IOException("웹 게임 서버를 열 포트를 찾지 못했습니다");
            }
        }
    }

    // 실행마다 같아야 해서 string.GetHashCode(실행마다 달라짐) 대신 SHA256 앞 4바이트
    public static int StablePortOffset(string projectId)
    {
        byte[] hash = SHA256.HashData(Encoding.UTF8.GetBytes(projectId));
        return (int)(BitConverter.ToUInt32(hash, 0) % PortCount);
    }

    private static HttpListener? TryStart(int port)
    {
        HttpListener listener = new();
        listener.Prefixes.Add($"http://127.0.0.1:{port}/");
        try
        {
            listener.Start();
            return listener;
        }
        catch (HttpListenerException)
        {
            listener.Close();
            return null;
        }
    }

    private int Run(HttpListener listener, int port)
    {
        _listener = listener;
        string root = _root;
        ReloadNotifier reload = new(root);
        _reload = reload;
        _ = Task.Run(() => Loop(listener, root, port, reload));
        return port;
    }

    private static int FindFreePort()
    {
        TcpListener probe = new(IPAddress.Loopback, 0);
        probe.Start();
        int port = ((IPEndPoint)probe.LocalEndpoint).Port;
        probe.Stop();
        return port;
    }

    private static async Task Loop(HttpListener listener, string root, int port, ReloadNotifier reload)
    {
        while (listener.IsListening)
        {
            HttpListenerContext context;
            try
            {
                context = await listener.GetContextAsync();
            }
            catch (Exception ex) when (ex is HttpListenerException or ObjectDisposedException or InvalidOperationException)
            {
                return;
            }

            _ = Task.Run(() => Handle(context, root, port, reload));
        }
    }

    private static async Task Handle(HttpListenerContext context, string root, int port, ReloadNotifier reload)
    {
        try
        {
            HttpListenerRequest request = context.Request;
            HttpListenerResponse response = context.Response;
            response.Headers["Cache-Control"] = "no-store";
            response.Headers["X-Content-Type-Options"] = "nosniff";
            bool hostOk = request.Headers["Host"] == $"127.0.0.1:{port}"; // 다른 호스트 이름으로 들어오는 요청(DNS 리바인딩) 거부
            bool methodOk = request.HttpMethod is "GET" or "HEAD";
            bool headOnly = "HEAD" == request.HttpMethod;
            string urlPath = request.Url?.AbsolutePath ?? "/";
            if (hostOk && methodOk && ReloadEventsPath == urlPath && false == headOnly)
            {
                // 브라우저는 같은 주소에 동시 연결 6개까지 — 새로 고침 연결이 그걸 다 쥐면 게임 파일 요청이 멈춘다.
                // 상한을 넘으면 204 (EventSource 는 204 를 받으면 다시 시도하지 않음 — 그 탭만 자동 새로 고침이 빠짐)
                if (false == reload.TryEnter())
                {
                    Reply(response, 204, "text/plain; charset=utf-8", Array.Empty<byte>(), headOnly: true);
                    return;
                }

                try
                {
                    await ServeReloadEvents(response, reload);
                }
                finally
                {
                    reload.Leave();
                }

                return;
            }

            if (hostOk && methodOk && ReloadScriptPath == urlPath)
            {
                Reply(response, 200, "text/javascript; charset=utf-8", ReloadScript, headOnly);
                return;
            }

            string? file = hostOk && methodOk ? ResolveFile(root, urlPath) : null;
            if (null == file)
            {
                Reply(response, hostOk && methodOk ? 404 : 403, "text/plain; charset=utf-8", "not found"u8.ToArray(), headOnly); // HEAD 에 본문을 쓰면 HttpListener 가 연결을 끊는다
                return;
            }

            string type = ContentTypes.TryGetValue(Path.GetExtension(file), out string? known) ? known : "application/octet-stream";
            byte[] body = File.ReadAllBytes(file);
            if (type.StartsWith("text/html", StringComparison.Ordinal))
            {
                body = InjectReloadTag(body);
            }

            Reply(response, 200, type, body, headOnly);
        }
        catch (Exception)
        {
            // 어떤 예외든(NotSupported·Argument 포함) 연결이 매달리지 않게 응답을 닫는다
            try
            {
                context.Response.Abort();
            }
            catch (Exception)
            {
                // 이미 끊긴 연결
            }
        }
    }

    // SSE 한 연결: 파일이 바뀌면 "data: reload", 아니면 20초마다 주석 한 줄(끊긴 탭을 알아채려고). 서버가 닫히면 끝
    private static async Task ServeReloadEvents(HttpListenerResponse response, ReloadNotifier reload)
    {
        response.StatusCode = 200;
        response.ContentType = "text/event-stream; charset=utf-8";
        response.SendChunked = true;
        Stream output = response.OutputStream;
        try
        {
            (long seen, Task changed) = reload.Snapshot();
            await output.WriteAsync(": gm\n\n"u8.ToArray());
            await output.FlushAsync();
            while (false == reload.Closed)
            {
                await Task.WhenAny(changed, Task.Delay(PingInterval));
                if (reload.Closed)
                {
                    break;
                }

                (long version, Task next) = reload.Snapshot();
                if (version != seen)
                {
                    // 탭이 곧 다시 불러오니 이 연결은 여기서 닫아 자리를 바로 비운다
                    await output.WriteAsync("data: reload\n\n"u8.ToArray());
                    await output.FlushAsync();
                    break;
                }

                changed = next;
                await output.WriteAsync(": ping\n\n"u8.ToArray());
                await output.FlushAsync();
            }

            response.Close();
        }
        catch (Exception ex) when (ex is HttpListenerException or IOException or ObjectDisposedException or InvalidOperationException)
        {
            // 탭이 닫혔거나 서버가 꺼짐
            response.Abort();
        }
    }

    // 새로 고침 스크립트 태그를 첫 <head …> 바로 뒤에 (없으면 첫 <html …> 뒤, 그것도 없으면 첫 <!doctype …> 뒤, 다 없으면 맨 앞).
    // 문서 앞쪽 태그라 인라인 스크립트 문자열 안의 '</body>' 에 잘못 끼울 일이 없다. 바이트로 찾아 원래 인코딩을 건드리지 않는다
    public static byte[] InjectReloadTag(byte[] html)
    {
        int at = AfterOpenTag(html, "<head"u8);
        if (at < 0)
        {
            at = AfterOpenTag(html, "<html"u8);
        }

        if (at < 0)
        {
            at = AfterOpenTag(html, "<!doctype"u8);
        }

        if (at < 0)
        {
            at = 0;
        }

        byte[] result = new byte[html.Length + ReloadTag.Length];
        Buffer.BlockCopy(html, 0, result, 0, at);
        Buffer.BlockCopy(ReloadTag, 0, result, at, ReloadTag.Length);
        Buffer.BlockCopy(html, at, result, at + ReloadTag.Length, html.Length - at);
        return result;
    }

    // 대소문자 무시로 처음 나오는 여는 태그(<head 다음 글자가 '>' 나 공백 — <header 는 아님)를 찾아 그 '>' 다음 위치. 없으면 -1
    private static int AfterOpenTag(byte[] html, ReadOnlySpan<byte> name)
    {
        for (int i = 0; i + name.Length < html.Length; i++)
        {
            bool match = true;
            for (int j = 0; j < name.Length; j++)
            {
                byte b = html[i + j];
                byte lower = b is >= (byte)'A' and <= (byte)'Z' ? (byte)(b + 32) : b;
                if (lower != name[j])
                {
                    match = false;
                    break;
                }
            }

            byte next = html[i + name.Length];
            if (false == match || false == (next == (byte)'>' || next == (byte)' ' || next == (byte)'\t' || next == (byte)'\r' || next == (byte)'\n'))
            {
                continue;
            }

            int close = Array.IndexOf(html, (byte)'>', i + name.Length);
            return close < 0 ? -1 : close + 1;
        }

        return -1;
    }

    private static void Reply(HttpListenerResponse response, int status, string type, byte[] body, bool headOnly)
    {
        response.StatusCode = status;
        response.ContentType = type;
        response.ContentLength64 = body.Length;
        if (false == headOnly)
        {
            response.OutputStream.Write(body, 0, body.Length);
        }

        response.Close();
    }

    // URL 경로 → 게임 폴더 안의 실제 파일. 폴더 밖·숨김(.으로 시작)·링크·없는 파일이면 null
    public static string? ResolveFile(string root, string urlPath)
    {
        string decoded;
        try
        {
            decoded = Uri.UnescapeDataString(urlPath);
        }
        catch (UriFormatException)
        {
            return null;
        }

        if (decoded.Contains('\\') || decoded.Contains('\0') || decoded.Contains(':'))
        {
            return null;
        }

        string[] segments = decoded.Split('/', StringSplitOptions.RemoveEmptyEntries);
        if (segments.Any(segment => segment.StartsWith('.')))
        {
            return null; // .. 와 숨김(.git 등) 모두
        }

        string rootFull = Path.GetFullPath(root).TrimEnd(Path.DirectorySeparatorChar);
        string target = Path.GetFullPath(Path.Combine(new[] { rootFull }.Concat(segments).ToArray()));
        if (decoded.EndsWith('/') || string.Equals(target, rootFull, StringComparison.OrdinalIgnoreCase) || Directory.Exists(target))
        {
            target = Path.Combine(target, "index.html");
        }

        bool inside = target.StartsWith(rootFull + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase);
        if (false == inside || false == File.Exists(target))
        {
            return null;
        }

        // 게임 폴더 안의 링크(정션·심볼릭)는 밖으로 나갈 수 있어 거부
        for (string? path = target; null != path && path.Length > rootFull.Length; path = Path.GetDirectoryName(path))
        {
            if ((new FileInfo(path).Attributes & FileAttributes.ReparsePoint) != 0)
            {
                return null;
            }
        }

        return target;
    }

    private void StopListener()
    {
        HttpListener? listener = _listener;
        _listener = null;
        _reload?.Dispose(); // 열린 SSE 연결이 끝나도록 먼저
        _reload = null;
        try
        {
            listener?.Close();
        }
        catch (Exception ex) when (ex is ObjectDisposedException or HttpListenerException)
        {
            // 이미 닫힘
        }
    }

    public void Dispose()
    {
        lock (_lock)
        {
            StopListener();
        }
    }
}

// 게임 폴더 변경 감시 → 판 번호를 올리고 기다리는 SSE 연결들을 깨운다.
// 숨김 경로(.git 등)는 무시하고, 저장 한 번에 이벤트가 여러 개 오니 300ms 조용해진 뒤 한 번만 올린다.
internal sealed class ReloadNotifier : IDisposable
{
    private const int QuietMs = 300;
    private const int MaxListeners = 3;
    private static readonly string[] IgnoredFolders = { "node_modules" }; // 숨김 점 폴더 말고도 무시할 큰 폴더

    private readonly object _lock = new();
    private readonly string _root;
    private readonly FileSystemWatcher? _watcher;
    private readonly Timer _quiet;
    private TaskCompletionSource _changed = new(TaskCreationOptions.RunContinuationsAsynchronously);
    private long _version;
    private int _listeners;
    private volatile bool _closed;

    public ReloadNotifier(string root)
    {
        _root = root;
        _quiet = new Timer(_ => Bump());
        try
        {
            FileSystemWatcher watcher = new(root)
            {
                IncludeSubdirectories = true,
                NotifyFilter = NotifyFilters.FileName | NotifyFilters.DirectoryName | NotifyFilters.LastWrite | NotifyFilters.Size,
                InternalBufferSize = 64 * 1024, // 기본 8KB 는 파일 여러 개를 한꺼번에 쓰면 넘친다
            };
            watcher.Error += (_, _) => Schedule(); // 넘쳐서 무엇이 바뀌었는지 놓쳤으면 일단 새로 고침
            watcher.Changed += (_, e) => OnChange(e.FullPath);
            watcher.Created += (_, e) => OnChange(e.FullPath);
            watcher.Deleted += (_, e) => OnChange(e.FullPath);
            watcher.Renamed += (_, e) => OnChange(e.FullPath);
            watcher.EnableRaisingEvents = true;
            _watcher = watcher;
        }
        catch (Exception ex) when (ex is ArgumentException or IOException or PlatformNotSupportedException or UnauthorizedAccessException)
        {
            _watcher = null; // 감시를 못 켜면 자동 새로 고침만 빠진다 (게임은 그대로 돈다)
        }
    }

    public bool Closed => _closed;

    // 지금 판 번호와 "다음 변경" 을 한 번에 — 사이에 생긴 변경을 놓치지 않게
    public (long Version, Task Changed) Snapshot()
    {
        lock (_lock)
        {
            return (_version, _changed.Task);
        }
    }

    private void OnChange(string fullPath)
    {
        if (_closed)
        {
            return;
        }

        string relative = Path.GetRelativePath(_root, fullPath);
        string[] segments = relative.Split(new[] { Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar }, StringSplitOptions.RemoveEmptyEntries);
        if (segments.Any(segment => segment.StartsWith('.') || IgnoredFolders.Contains(segment, StringComparer.OrdinalIgnoreCase)))
        {
            return; // .git 커밋·숨김 파일·node_modules 는 게임 화면과 무관
        }

        Schedule();
    }

    private void Schedule()
    {
        if (_closed)
        {
            return;
        }

        try
        {
            _quiet.Change(QuietMs, Timeout.Infinite);
        }
        catch (ObjectDisposedException)
        {
            // 막 닫힘
        }
    }

    public bool TryEnter()
    {
        if (Interlocked.Increment(ref _listeners) <= MaxListeners)
        {
            return true;
        }

        Interlocked.Decrement(ref _listeners);
        return false;
    }

    public void Leave() => Interlocked.Decrement(ref _listeners);

    private void Bump()
    {
        TaskCompletionSource fired;
        lock (_lock)
        {
            _version++;
            fired = _changed;
            _changed = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        }

        fired.TrySetResult();
    }

    public void Dispose()
    {
        _closed = true;
        _watcher?.Dispose();
        _quiet.Dispose();
        TaskCompletionSource fired;
        lock (_lock)
        {
            fired = _changed;
        }

        fired.TrySetResult();
    }
}
