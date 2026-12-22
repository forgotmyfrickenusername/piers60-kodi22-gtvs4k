#!/usr/bin/env python3
"""
Piers60 Studio — Fail-Fast Kodi 22.0 RC2 (22.0rc2-Piers) Source Patcher
Verifies exact target C++ symbols/anchors and applies every enabled Piers60 optimization.
Exits non-zero immediately if ANY target fails to match (never silently builds stock Kodi).
"""
import subprocess
import sys
from pathlib import Path

ENABLE_STRIP_PVR = True
ENABLE_ASYNC_PBO = True
ENABLE_FAST_JPEG = True
ENABLE_4THREAD_CACHE = True
ENABLE_SQLITE_WAL = True
ENABLE_DIRTY_COALESCE = True
ENABLE_PINNED_UI_RAM = True


def apply_anchor(root: Path, rel_path: str, old: str, new: str, marker: str) -> None:
    target = root / rel_path
    if not target.is_file():
        print(f"ERROR: Target source file missing: {target}", file=sys.stderr)
        sys.exit(1)
    text = target.read_text(encoding="utf-8")
    if marker in text:
        print(f"[OK] Already patched ({marker}): {rel_path}")
        return
    count = text.count(old)
    if count != 1:
        print(f"ERROR: Expected 1 anchor match in {rel_path}, found {count}!", file=sys.stderr)
        sys.exit(1)
    target.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"[PATCHED] {rel_path} ({marker})")


def main() -> None:
    if len(sys.argv) != 2:
        print("Usage: python3 apply-piers60-patches.py <kodi-src-dir>", file=sys.stderr)
        sys.exit(1)
    root = Path(sys.argv[1]).resolve()

    if ENABLE_STRIP_PVR:
        apply_anchor(
            root,
            "xbmc/pvr/PVRManager.cpp",
            """void CPVRManager::Init() const
{
  m_addons->DestroyClients();

  // Initialize PVR client addons and start PVR manager thread.
  CServiceBroker::GetJobManager()->Submit(
      [this]
      {
        m_addons->Start();
        return true;
      },
      CJob::PRIORITY_DEDICATED);
}

void CPVRManager::Start()
{
  std::unique_lock initLock(m_startStopMutex);""",
            """void CPVRManager::Init() const
{
  // Piers60: Bypass PVR addon startup & background job thread (0 MB RAM, 0 EPG SQLite locks)
  CLog::Log(LOGINFO, "Piers60: PVRManager::Init() bypassed (No-PVR GTVS-4K build)");
  return;
}

void CPVRManager::Start()
{
  // Piers60: Bypass PVR worker thread & EPG16 database initialization
  CLog::Log(LOGINFO, "Piers60: PVRManager::Start() bypassed (No-PVR GTVS-4K build)");
  return;
  std::unique_lock initLock(m_startStopMutex);""",
            "Piers60: PVRManager::Init() bypassed",
        )

    if ENABLE_4THREAD_CACHE:
        apply_anchor(
            root,
            "xbmc/TextureCache.cpp",
            """unsigned int BackgroundJobsAtOnce()
{
  return std::max(1U, CJobManager::GetMaxPausableWorkers() / 2);
}
} // namespace

CTextureCache::CTextureCache()
  : CJobQueue(false, 1, CJob::PRIORITY_LOW_PAUSABLE), m_cleanTimer{[this]() { CleanTimer(); }}""",
            """unsigned int BackgroundJobsAtOnce()
{
  // Piers60: Saturate MT8696T quad Cortex-A55 cores during multi-widget art caching
  return std::max(4U, CJobManager::GetMaxPausableWorkers());
}
} // namespace

CTextureCache::CTextureCache()
  : CJobQueue(false, 4, CJob::PRIORITY_LOW_PAUSABLE), m_cleanTimer{[this]() { CleanTimer(); }}""",
            "Piers60: Saturate MT8696T",
        )

    if ENABLE_SQLITE_WAL:
        apply_anchor(
            root,
            "xbmc/TextureDatabase.cpp",
            """bool CTextureDatabase::Open()
{
  return CDatabase::Open();
}""",
            """bool CTextureDatabase::Open()
{
  if (!CDatabase::Open())
    return false;

  // Piers60: Enable SQLite WAL + 64 MB mmap + 16 MB page cache on Textures13.db
  if (m_pDS)
  {
    m_pDS->exec("PRAGMA journal_mode=WAL;");
    m_pDS->exec("PRAGMA synchronous=NORMAL;");
    m_pDS->exec("PRAGMA mmap_size=67108864;");
    m_pDS->exec("PRAGMA cache_size=-16384;");
  }
  return true;
}""",
            "Piers60: Enable SQLite WAL",
        )

    if ENABLE_FAST_JPEG:
        apply_anchor(
            root,
            "xbmc/guilib/FFmpegImage.cpp",
            """  if (avcodec_open2(m_codec_ctx, codec, NULL) < 0)""",
            """  // Piers60: ARMv7-A NEON fast integer DCT & fast decode flags for artwork ingest
#ifdef FF_DCT_FASTINT
  m_codec_ctx->dct_algo = FF_DCT_FASTINT;
#endif
#ifdef AV_CODEC_FLAG2_FAST
  m_codec_ctx->flags2 |= AV_CODEC_FLAG2_FAST;
#endif
#ifdef AV_CODEC_FLAG_LOW_DELAY
  m_codec_ctx->flags |= AV_CODEC_FLAG_LOW_DELAY;
#endif

  if (avcodec_open2(m_codec_ctx, codec, NULL) < 0)""",
            "Piers60: ARMv7-A NEON fast integer DCT",
        )

    if ENABLE_ASYNC_PBO:
        apply_anchor(
            root,
            "xbmc/guilib/TextureGLES.cpp",
            """#include <memory>""",
            """#include <cstring>
#include <memory>""",
            "#include <cstring>",
        )
        apply_anchor(
            root,
            "xbmc/guilib/TextureGLES.cpp",
            """  const int formatType = m_textureFormat & KD_TEX_FMT_TYPE_MASK;
  if (formatType == KD_TEX_FMT_SDR || formatType == KD_TEX_FMT_HDR)
  {
    glTexImage2D(GL_TEXTURE_2D, 0, glesFormat.internalFormat, m_textureWidth, m_textureHeight, 0,
                 glesFormat.format, glesFormat.type, m_pixels);
  }""",
            """  const int formatType = m_textureFormat & KD_TEX_FMT_TYPE_MASK;
#if defined(GL_ES_VERSION_3_0)
  // Piers60: Stage 128x128+ SDR/HDR artwork via rotating OpenGL ES 3.0 PBOs
  // Avoids synchronous glTexImage2D CPU->GPU stalls on PowerVR GE9215 during fast widget scrolls
  bool uploadedViaPbo = false;
  if (m_isGLESVersion30orNewer &&
      (formatType == KD_TEX_FMT_SDR || formatType == KD_TEX_FMT_HDR) &&
      m_textureWidth >= 128 && m_textureHeight >= 128 && m_textureWidth <= maxSize)
  {
    const size_t byteSize = static_cast<size_t>(GetPitch()) * static_cast<size_t>(GetRows());
    if (byteSize > 0 && byteSize <= (32U * 1024U * 1024U))
    {
      static GLuint s_pboRing[2] = {0, 0};
      static unsigned int s_pboIndex = 0;
      if (s_pboRing[0] == 0)
        glGenBuffers(2, s_pboRing);

      const GLuint activePbo = s_pboRing[s_pboIndex & 1U];
      s_pboIndex ^= 1U;

      glBindBuffer(GL_PIXEL_UNPACK_BUFFER, activePbo);
      glBufferData(GL_PIXEL_UNPACK_BUFFER, static_cast<GLsizeiptr>(byteSize), nullptr,
                   GL_STREAM_DRAW);
      void* mapped = glMapBufferRange(
          GL_PIXEL_UNPACK_BUFFER, 0, static_cast<GLsizeiptr>(byteSize),
          GL_MAP_WRITE_BIT | GL_MAP_INVALIDATE_BUFFER_BIT | GL_MAP_UNSYNCHRONIZED_BIT);
      if (mapped)
      {
        std::memcpy(mapped, m_pixels, byteSize);
        glUnmapBuffer(GL_PIXEL_UNPACK_BUFFER);
        glTexImage2D(GL_TEXTURE_2D, 0, glesFormat.internalFormat, m_textureWidth, m_textureHeight,
                     0, glesFormat.format, glesFormat.type, nullptr);
        uploadedViaPbo = true;
      }
      glBindBuffer(GL_PIXEL_UNPACK_BUFFER, 0);
    }
  }
  if (!uploadedViaPbo)
#endif
  if (formatType == KD_TEX_FMT_SDR || formatType == KD_TEX_FMT_HDR)
  {
    glTexImage2D(GL_TEXTURE_2D, 0, glesFormat.internalFormat, m_textureWidth, m_textureHeight, 0,
                 glesFormat.format, glesFormat.type, m_pixels);
  }""",
            "Piers60: Stage 128x128+ SDR/HDR artwork",
        )

    if ENABLE_DIRTY_COALESCE:
        apply_anchor(
            root,
            "xbmc/guilib/DirtyRegionTracker.cpp",
            """void CDirtyRegionTracker::MarkDirtyRegion(const CDirtyRegion &region)
{
  if (!region.IsEmpty())
    m_markedRegions.push_back(region);
}""",
            """void CDirtyRegionTracker::MarkDirtyRegion(const CDirtyRegion &region)
{
  if (region.IsEmpty())
    return;

  // Piers60: Coalesce nearby overlapping widget focus rects into minimal 4K GPU scissor tiles
  constexpr float kMergeSlopPx = 24.0f;
  for (auto& existing : m_markedRegions)
  {
    if (existing.GetAge() == region.GetAge() &&
        existing.x1 - kMergeSlopPx <= region.x2 &&
        existing.x2 + kMergeSlopPx >= region.x1 &&
        existing.y1 - kMergeSlopPx <= region.y2 &&
        existing.y2 + kMergeSlopPx >= region.y1)
    {
      existing.Union(region);
      return;
    }
  }
  m_markedRegions.push_back(region);
}""",
            "Piers60: Coalesce nearby overlapping widget focus rects",
        )

    if ENABLE_PINNED_UI_RAM:
        apply_anchor(
            root,
            "xbmc/guilib/TextureManager.cpp",
            """void CGUITextureManager::FreeUnusedTextures(unsigned int timeDelay)
{
  std::unique_lock lock(CServiceBroker::GetWinSystem()->GetGfxContext());
  for (auto i = m_unusedTextures.begin(); i != m_unusedTextures.end();)
  {
    auto now = std::chrono::steady_clock::now();
    auto duration = std::chrono::duration_cast<std::chrono::milliseconds>(now - i->second);

    if (duration.count() >= timeDelay)
    {
      delete i->first;
      i = m_unusedTextures.erase(i);
    }
    else
      ++i;
  }""",
            """void CGUITextureManager::FreeUnusedTextures(unsigned int timeDelay)
{
  std::unique_lock lock(CServiceBroker::GetWinSystem()->GetGfxContext());
  // Piers60: Pinned UI Texture RAM Pool — keep up to 260 released Home/widget textures resident
  // in RAM for instant zero-I/O resurrection in Load() while browsing (still frees all on timeDelay == 0).
  constexpr size_t kPinnedPoolLimit = 260;
  constexpr long long kPinnedRetentionMs = 600000;
  const long long effectiveDelay =
      (timeDelay > 0) ? std::max<long long>(timeDelay, kPinnedRetentionMs) : 0;

  for (auto i = m_unusedTextures.begin(); i != m_unusedTextures.end();)
  {
    auto now = std::chrono::steady_clock::now();
    auto duration = std::chrono::duration_cast<std::chrono::milliseconds>(now - i->second);
    const bool overPoolCap = (timeDelay > 0 && m_unusedTextures.size() > kPinnedPoolLimit);

    if (overPoolCap || duration.count() >= effectiveDelay)
    {
      delete i->first;
      i = m_unusedTextures.erase(i);
    }
    else
      ++i;
  }""",
            "Piers60: Pinned UI Texture RAM Pool",
        )

    print("\n=== Verified Piers60 git diff --stat ===")
    subprocess.run(["git", "diff", "--stat"], cwd=root, check=True)


if __name__ == "__main__":
    main()
