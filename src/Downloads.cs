using System;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Security.Cryptography;
using System.Text.RegularExpressions;
using System.Threading;

namespace StationeersSetup
{
    public sealed class Package
    {
        public string Path, Version, Source, SHA256;
        public bool Verified;
    }

    internal static class Downloads
    {
        [DataContract]
        sealed class Release
        {
            [DataMember(IsRequired = true)] public string tag_name { get; set; }
            [DataMember(IsRequired = true)] public bool draft { get; set; }
            [DataMember(IsRequired = true)] public bool prerelease { get; set; }
            [DataMember(IsRequired = true)] public Asset[] assets { get; set; }
        }

        [DataContract]
        sealed class Asset
        {
            [DataMember] public string name { get; set; }
            [DataMember] public string browser_download_url { get; set; }
            [DataMember] public long size { get; set; }
            [DataMember] public string digest { get; set; }
        }

        public static Package[] Fetch(string destination, Action<string> status, CancellationToken cancel)
        {
            cancel.ThrowIfCancellationRequested();
            ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
            status("Checking official GitHub releases...");
            return new[] {
                FetchOne("BepInEx/BepInEx", @"\Av?5\.", @"\ABepInEx_win_x64_5\.[a-zA-Z0-9._-]+\.zip\z",
                    "BepInEx.dll", destination, status, cancel),
                FetchOne("StationeersLaunchPad/StationeersLaunchPad", ".",
                    @"\AStationeersLaunchPad-client-[a-zA-Z0-9._-]+\.zip\z",
                    "StationeersLaunchPad.dll", destination, status, cancel)
            };
        }

        static Package FetchOne(string repo, string tagPattern, string filePattern, string dll,
                                string destination, Action<string> status, CancellationToken cancel)
        {
            // GitHub lists releases newest first. Never substitute an older release if the
            // latest supported stable release is missing the expected Windows client ZIP.
            var serializer = new DataContractJsonSerializer(typeof(Release[]));
            for (int page = 1; page <= 20; page++)
            {
                string url = "https://api.github.com/repos/" + repo + "/releases?per_page=100&page=" + page;
                Release[] releases;
                using (var json = new MemoryStream())
                {
                    ReadUrl(url, json, 16 * 1024 * 1024, true, cancel);
                    json.Position = 0;
                    releases = (Release[])serializer.ReadObject(json);
                }
                foreach (var release in releases)
                {
                    if (release.draft || release.prerelease || !Regex.IsMatch(release.tag_name, tagPattern)) continue;
                    var matches = release.assets.Where(a => Regex.IsMatch(a.name, filePattern,
                        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant)).ToArray();
                    if (matches.Length != 1)
                        throw new InvalidDataException("Unexpected release files for " + repo + " " + release.tag_name + ".");
                    var asset = matches[0];
                    if (!Regex.IsMatch(release.tag_name, @"\A[a-zA-Z0-9][a-zA-Z0-9._-]*\z") ||
                        asset.browser_download_url != "https://github.com/" + repo + "/releases/download/" +
                            release.tag_name + "/" + asset.name || asset.size <= 0 || asset.size > 128 * 1024 * 1024)
                        throw new InvalidDataException("Unexpected GitHub download address or size for " + repo + ".");
                    status("Downloading " + asset.name + "...");
                    return Save(asset, release.tag_name, dll, destination, cancel);
                }
                if (releases.Length < 100) break;
            }
            throw new InvalidDataException("No compatible stable release found for " + repo + ".");
        }

        static Package Save(Asset asset, string tag, string dll, string destination, CancellationToken cancel)
        {
            string path = Path.Combine(destination, asset.name);
            string partial = path + ".partial";
            bool created = false;
            try
            {
                string hash;
                using (var output = new FileStream(partial, FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None))
                {
                    created = true;
                    ReadUrl(asset.browser_download_url, output, asset.size, false, cancel);
                    if (output.Length != asset.size)
                        throw new InvalidDataException("Incomplete download of " + asset.name + ". Please retry.");
                    output.Position = 0;
                    using (var sha = SHA256.Create())
                        hash = BitConverter.ToString(sha.ComputeHash(output)).Replace("-", "");
                    if (!string.IsNullOrEmpty(asset.digest) &&
                        !string.Equals(asset.digest, "sha256:" + hash, StringComparison.OrdinalIgnoreCase))
                        throw new InvalidDataException("GitHub checksum mismatch for " + asset.name + ".");
                    output.Position = 0;
                    using (var zip = new ZipArchive(output, ZipArchiveMode.Read, true))
                        if (zip.Entries.Count(e => e.Length > 0 &&
                            string.Equals(e.Name, dll, StringComparison.OrdinalIgnoreCase)) != 1)
                            throw new InvalidDataException("Expected exactly one " + dll + " in " + asset.name + ".");
                }
                cancel.ThrowIfCancellationRequested();
                File.Move(partial, path);
                created = false;
                return new Package { Path = path, Source = asset.browser_download_url, Version = tag,
                                     SHA256 = hash, Verified = !string.IsNullOrEmpty(asset.digest) };
            }
            finally
            {
                if (created) File.Delete(partial);
            }
        }

        static void ReadUrl(string url, Stream target, long maxBytes, bool metadata, CancellationToken cancel)
        {
            var uri = new Uri(url);
            // Release downloads normally redirect to GitHub's signed asset storage.
            for (int hops = 0; hops < 5; hops++)
            {
                cancel.ThrowIfCancellationRequested();
                var request = (HttpWebRequest)WebRequest.Create(uri);
                request.Method = "GET";
                request.UserAgent = "Stationeers-Setup/1.1";
                request.Accept = metadata ? "application/vnd.github+json" : "application/octet-stream";
                request.Timeout = 60000;
                request.ReadWriteTimeout = 60000;
                request.AllowAutoRedirect = false;
                request.AutomaticDecompression = DecompressionMethods.GZip | DecompressionMethods.Deflate;
                try
                {
                    using (cancel.Register(request.Abort))
                    using (var response = (HttpWebResponse)request.GetResponse())
                    {
                        if ((int)response.StatusCode >= 300 && (int)response.StatusCode < 400)
                        {
                            Uri redirect;
                            if (metadata || !Uri.TryCreate(uri, response.Headers["Location"], out redirect) ||
                                redirect.Scheme != "https" || !redirect.IsDefaultPort || redirect.UserInfo.Length != 0 ||
                                (redirect.Host != "github.com" &&
                                 !redirect.Host.EndsWith(".githubusercontent.com", StringComparison.OrdinalIgnoreCase)))
                                throw new InvalidDataException("Unexpected GitHub redirect. Please check your connection.");
                            uri = redirect;
                            continue;
                        }
                        if (response.StatusCode != HttpStatusCode.OK)
                            throw new InvalidDataException("Unexpected response from GitHub. Please retry.");
                        using (var input = response.GetResponseStream())
                        {
                            var buffer = new byte[65536];
                            int count;
                            while ((count = input.Read(buffer, 0, buffer.Length)) > 0)
                            {
                                cancel.ThrowIfCancellationRequested();
                                if (target.Position + count > maxBytes)
                                    throw new InvalidDataException("GitHub response exceeded the expected size.");
                                target.Write(buffer, 0, count);
                            }
                        }
                        cancel.ThrowIfCancellationRequested();
                        return;
                    }
                }
                catch (WebException error)
                {
                    using (var response = error.Response as HttpWebResponse)
                    {
                        cancel.ThrowIfCancellationRequested();
                        if (response != null && ((int)response.StatusCode == 403 || (int)response.StatusCode == 429))
                            throw new IOException("GitHub denied or rate-limited the request. Please try again later.", error);
                        throw new IOException("Could not download from GitHub. " + error.Message, error);
                    }
                }
                catch (IOException)
                {
                    cancel.ThrowIfCancellationRequested();
                    throw;
                }
            }
            throw new InvalidDataException("Too many GitHub redirects.");
        }
    }
}
