#!/usr/bin/env bash
# Build the pinned PS4-side FreeType and FFmpeg libraries required by WinePS4 v01.31.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KIT="$HOME/ps4-kit"
PSB="${PSB:-$HOME/ps4kit-build}"
OUT="$HOME/wineps4-build"
WINEPS4="$ROOT/vendor/WinePS4"
JOBS="${JOBS:-2}"
OPENORBIS="${OPENORBIS:-/opt/pacbrew/ps4/openorbis}"
export PSB OPENORBIS JOBS
source "$KIT/toolchain/env.sh"
export PATH="$KIT/toolchain/bin:$PATH"
# ps4-kit stores these wrappers without executable mode in the pinned revision.
chmod 0755 "$KIT/toolchain/bin/ps4-cc" "$KIT/toolchain/bin/ps4-c++"
mkdir -p "$OUT/src" "$OUT/logs"

# Exercise the exact PS4 linker wrapper before Autoconf, and retain its verbose link line.
printf '%s\n' 'int main(void) { return 0; }' > "$OUT/src/ps4-cc-probe.c"
"$KIT/toolchain/bin/ps4-cc" -v "$OUT/src/ps4-cc-probe.c" -o "$OUT/src/ps4-cc-probe.elf" > "$OUT/logs/ps4-cc-probe.log" 2>&1 || { tail -100 "$OUT/logs/ps4-cc-probe.log"; exit 1; }
test -s "$OUT/src/ps4-cc-probe.elf" || { cat "$OUT/logs/ps4-cc-probe.log"; ls -la "$OUT/src"; exit 1; }
echo "PS4 compiler/linker probe passed."

fail() { echo "PS4 media dependency build: $*" >&2; exit 2; }
[[ -s "$WINEPS4/scripts/ffmpeg-media.patch" ]] || fail "pinned WinePS4 FFmpeg patch missing"
[[ -s "$PS4_SYSROOT/lib/libz.a" ]] || fail "PS4 zlib missing from seeded sysroot"
[[ -s "$PS4_SYSROOT/lib/libssl.a" && -s "$PS4_SYSROOT/lib/libcrypto.a" ]] || fail "PS4 OpenSSL missing from seeded sysroot"
mkdir -p "$OUT/src" "$OUT/logs"

# FreeType 2.13.3: static, no optional host libraries, with the include layout expected by app/CMakeLists.txt.
FREETYPE_ARCHIVE="$OUT/src/freetype-2.13.3.tar.xz"
curl -fL --retry 4 --retry-all-errors --connect-timeout 30 --max-time 900 \
  --proto '=https' --tlsv1.2 -o "$FREETYPE_ARCHIVE" \
  https://downloads.sourceforge.net/project/freetype/freetype2/2.13.3/freetype-2.13.3.tar.xz
echo "0550350666d427c74daeb85d5ac7bb353acba5f76956395995311a9c6f063289  $FREETYPE_ARCHIVE" | sha256sum --check -
rm -rf "$OUT/src/freetype-2.13.3" "$OUT/freetype-build"
tar -xJf "$FREETYPE_ARCHIVE" -C "$OUT/src"
test -x "$OUT/src/freetype-2.13.3/configure" || { find "$OUT/src/freetype-2.13.3" -maxdepth 2 -type f | head -40; exit 1; }
echo "FreeType source extracted."
mkdir -p "$OUT/freetype-build"
cd "$OUT/freetype-build"
env CC="$KIT/toolchain/bin/ps4-cc" AR="$PS4_AR" RANLIB="$PS4_RANLIB" \
  CFLAGS="-O2" "$OUT/src/freetype-2.13.3/configure" \
  --host=x86_64-unknown-freebsd --prefix="$OUT/freetype" --includedir="$OUT/freetype/include" \
  --disable-shared --enable-static --without-zlib --without-bzip2 --without-png --without-harfbuzz \
  > "$OUT/logs/freetype-configure.log" 2>&1 || { echo "FreeType configure failed"; cat "$OUT/logs/freetype-configure.log"; grep -n -B8 -A16 -E "conftest|error:|ld.lld|undefined|cannot find|cannot open" "$OUT/freetype-build/config.log" 2>/dev/null | tail -160 || true; exit 1; }
echo "FreeType configured."
make -j"$JOBS" > "$OUT/logs/freetype-build.log" 2>&1 || { tail -100 "$OUT/logs/freetype-build.log"; exit 1; }
make install >> "$OUT/logs/freetype-build.log" 2>&1 || { tail -100 "$OUT/logs/freetype-build.log"; exit 1; }
if [[ ! -e "$OUT/freetype/include/ft2build.h" && -s "$OUT/freetype/include/freetype2/ft2build.h" ]]; then
  ln -s freetype2/ft2build.h "$OUT/freetype/include/ft2build.h"
  ln -s freetype2/freetype "$OUT/freetype/include/freetype"
fi
test -s "$OUT/freetype/lib/libfreetype.a" || { find "$OUT/freetype" -maxdepth 4 -type f | head -80; exit 1; }
test -s "$OUT/freetype/include/ft2build.h" || { find "$OUT/freetype/include" -maxdepth 4 -type f | head -80; exit 1; }
test -d "$OUT/freetype/include/freetype"

# FFmpeg 7.1.1: build two static variants from the same checksum-pinned source.
FFMPEG_ARCHIVE="$OUT/src/ffmpeg-7.1.1.tar.xz"
curl -fL --retry 4 --retry-all-errors --connect-timeout 30 --max-time 900 \
  --proto '=https' --tlsv1.2 -o "$FFMPEG_ARCHIVE" https://ffmpeg.org/releases/ffmpeg-7.1.1.tar.xz
echo "733984395e0dbbe5c046abda2dc49a5544e7e0e1e2366bba849222ae9e3a03b1  $FFMPEG_ARCHIVE" | sha256sum --check -
rm -rf "$OUT/src/ffmpeg-7.1.1"
tar -xJf "$FFMPEG_ARCHIVE" -C "$OUT/src"
FFMPEG_ORIG="$OUT/src/ffmpeg-7.1.1"
TC="$KIT/toolchain/bin"
AR="$(command -v "$PS4_AR")"
RANLIB="$(command -v "$PS4_RANLIB")"
NM="$(command -v "llvm-nm-$CLANG_VER")"
STRIP="$(command -v "llvm-strip-$CLANG_VER")"

IMAGE_DECODERS=png,apng,bmp,gif,webp,tiff,hevc,mjpeg,jpeg2000,targa,ppm,pgm,pgmyuv,pbm,pam,qoi,sgi,pcx,dds
VIDEO_DECODERS=h264,mpeg1video,mpeg2video,mpeg4,vc1,wmv1,wmv2,wmv3,theora
AUDIO_DECODERS=aac,mp1float,mp2float,mp3float,wmav1,wmav2,wmapro,vorbis,pcm_u8,pcm_s16le,pcm_s16be,pcm_s24le,pcm_s32le,pcm_f32le,pcm_f64le
IMAGE_DEMUXERS=image2,image_png_pipe,image_bmp_pipe,image_gif_pipe,gif,image_webp_pipe,image_tiff_pipe,image_jpeg_pipe,image_j2k_pipe,image_ppm_pipe,image_pgm_pipe,image_pbm_pipe,image_pam_pipe,image_qoi_pipe,image_sgi_pipe,image_pcx_pipe,image_dds_pipe,hevc
MEDIA_DEMUXERS=mov,asf,avi,mpegps,mpegts,mpegvideo,m4v,h264,ogg,matroska,mp3,aac,wav
PARSERS=png,bmp,gif,webp,hevc,mjpeg,jpeg2000,pnm,h264,mpegvideo,mpeg4video,vc1,mpegaudio,aac,vorbis

# Full media variant: apply WinePS4's memory-footprint patch (float transforms only, up to 131072 points).
rm -rf "$OUT/src/ffmpeg-media-src" "$OUT/ffmpeg-media-build" "$OUT/ffmpeg-media"
cp -a "$FFMPEG_ORIG" "$OUT/src/ffmpeg-media-src"
patch -d "$OUT/src/ffmpeg-media-src" -p1 --no-backup-if-mismatch < "$WINEPS4/scripts/ffmpeg-media.patch" > "$OUT/logs/ffmpeg-media-patch.log"
mkdir -p "$OUT/ffmpeg-media-build"
cd "$OUT/ffmpeg-media-build"
"$OUT/src/ffmpeg-media-src/configure" --prefix="$OUT/ffmpeg-media" --enable-cross-compile --target-os=freebsd --arch=x86_64 --cpu=btver2 \
  --cc="$TC/ps4-cc" --cxx="$TC/ps4-c++" --ld="$TC/ps4-cc" --ar="$AR" --ranlib="$RANLIB" --nm="$NM" --strip="$STRIP" \
  --pkg-config=false --enable-static --disable-shared --enable-pic --disable-programs --disable-doc --disable-network \
  --disable-autodetect --disable-iconv --x86asmexe=nasm --disable-debug --disable-everything \
  --enable-avcodec --enable-avformat --enable-avutil --enable-swscale --enable-swresample --disable-avdevice --disable-avfilter \
  --enable-decoder="$IMAGE_DECODERS,$VIDEO_DECODERS,$AUDIO_DECODERS" \
  --enable-demuxer="$IMAGE_DEMUXERS,$MEDIA_DEMUXERS" --enable-parser="$PARSERS" \
  --enable-bsf=h264_mp4toannexb,null --enable-protocol=file --extra-cflags=-O2 \
  > "$OUT/logs/ffmpeg-media-configure.log" 2>&1 || { tail -100 "$OUT/logs/ffmpeg-media-configure.log"; exit 1; }
make -j"$JOBS" > "$OUT/logs/ffmpeg-media-build.log" 2>&1 || { tail -120 "$OUT/logs/ffmpeg-media-build.log"; exit 1; }
make install >> "$OUT/logs/ffmpeg-media-build.log" 2>&1
for lib in avformat avcodec avutil swscale swresample; do test -s "$OUT/ffmpeg-media/lib/lib$lib.a" || fail "missing FFmpeg media lib$lib.a"; done

# Lite variant: image decoders only; no video decoder set.
rm -rf "$OUT/src/ffmpeg-img-src" "$OUT/ffmpeg-img-build" "$OUT/ffmpeg-img"
cp -a "$FFMPEG_ORIG" "$OUT/src/ffmpeg-img-src"
mkdir -p "$OUT/ffmpeg-img-build"
cd "$OUT/ffmpeg-img-build"
"$OUT/src/ffmpeg-img-src/configure" --prefix="$OUT/ffmpeg-img" --enable-cross-compile --target-os=freebsd --arch=x86_64 --cpu=btver2 \
  --cc="$TC/ps4-cc" --cxx="$TC/ps4-c++" --ld="$TC/ps4-cc" --ar="$AR" --ranlib="$RANLIB" --nm="$NM" --strip="$STRIP" \
  --pkg-config=false --enable-static --disable-shared --enable-pic --disable-programs --disable-doc --disable-network \
  --disable-autodetect --disable-iconv --x86asmexe=nasm --disable-debug --disable-everything \
  --enable-avcodec --enable-avformat --enable-avutil --enable-swscale --disable-swresample --disable-avdevice --disable-avfilter \
  --enable-decoder="$IMAGE_DECODERS" \
  --enable-demuxer=image2,image_png_pipe,image_bmp_pipe,image_gif_pipe,gif,image_webp_pipe,image_tiff_pipe,image_jpeg_pipe,image_j2k_pipe,image_ppm_pipe,image_pgm_pipe,image_pbm_pipe,image_pam_pipe,image_qoi_pipe,image_sgi_pipe,image_pcx_pipe,image_dds_pipe,mov,hevc \
  --enable-parser=png,bmp,gif,webp,hevc,mjpeg,jpeg2000,pnm --enable-protocol=file --extra-cflags=-O2 \
  > "$OUT/logs/ffmpeg-img-configure.log" 2>&1 || { tail -100 "$OUT/logs/ffmpeg-img-configure.log"; exit 1; }
make -j"$JOBS" > "$OUT/logs/ffmpeg-img-build.log" 2>&1 || { tail -120 "$OUT/logs/ffmpeg-img-build.log"; exit 1; }
make install >> "$OUT/logs/ffmpeg-img-build.log" 2>&1
for lib in avformat avcodec avutil swscale; do test -s "$OUT/ffmpeg-img/lib/lib$lib.a" || fail "missing FFmpeg image lib$lib.a"; done

# Provenance and reproducible dependency artifact.
mkdir -p "$ROOT/dist"
{
  echo "WinePS4=31372f9397eb0207627c88df238af9351d358bd5"
  echo "ps4-kit=d01df4b0c847c3a004299f5f52cc0f721ec29d56"
  echo "FreeType=2.13.3"
  echo "FreeType_SHA256=0550350666d427c74daeb85d5ac7bb353acba5f76956395995311a9c6f063289"
  echo "FFmpeg=7.1.1"
  echo "FFmpeg_SHA256=733984395e0dbbe5c046abda2dc49a5544e7e0e1e2366bba849222ae9e3a03b1"
  echo "FFmpeg_media_patch=vendor/WinePS4/scripts/ffmpeg-media.patch"
  echo "Target=$PS4_TARGET"
  echo "CPU=btver2"
} > "$OUT/PS4-MEDIA-MANIFEST.txt"
tar -czf "$RUNNER_TEMP/wineps4-ps4-media-deps.tar.gz" -C "$HOME" wineps4-build/freetype wineps4-build/ffmpeg-media wineps4-build/ffmpeg-img wineps4-build/PS4-MEDIA-MANIFEST.txt
sha256sum "$RUNNER_TEMP/wineps4-ps4-media-deps.tar.gz"
echo "FreeType and both FFmpeg variants built and verified."

# End of pinned dependency build script.
