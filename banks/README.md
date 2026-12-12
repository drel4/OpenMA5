# Yamaha voice banks

Original banks supplied with the project's reference material:

| Target | 16-voice bank | 32-voice bank |
|---|---|---|
| MA3 | `DefMA3_16.vm3`, `DefMA3_16U.vm3` | `DefMA3_32.vm3`, `DefMA3_32U.vm3` |
| MA5 | `DefMA5_16.vm5`, `DefMA5_16U.vm5` | `DefMA5_32.vm5`, `DefMA5_32U.vm5` |

Files are copied byte-for-byte; see `SHA256SUMS.txt`. OpenMA5 already embeds
the standard bank parameters, so external banks are optional. The U variants
are preserved as supplied; listing them does not imply full format support.

Use **File > Load voice bank...** in the Windows player, or:

```bat
build\openma5.exe --play song.mid --bank banks\DefMA5_32.vm5
```

Bank/program selections in the song must address the imported voices. This
does not remap their addresses or replace every built-in voice automatically.
These are Yamaha-derived files, not WTFPL-licensed OpenMA5 code; see
[NOTICE.md](../NOTICE.md).
