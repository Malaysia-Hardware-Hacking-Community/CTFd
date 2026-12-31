# M0DUL0CTF commands

## Choose your toolkit

All five boards advertise as `M0DUL0CTF`. Connect only to your assigned ESP32. Match the address on its label or ask the crew to identify it on your Mac. Use one client at a time.

<details name="toolkit">
<summary><strong>BlueZ</strong> <span>Linux · gratttool / gatttool</span></summary>

**Tested on the booth hardware.** Use Bash with BlueZ, `xxd` and either `gratttool` or `gatttool`. Keep the same terminal open so it remembers your inputs.

### Choose your badge

With `gratttool`, stop the scan with Ctrl+C when you see your badge.

```bash
gratttool --scan
read -rp 'Badge Bluetooth address: ' TARGET
gratttool -b "$TARGET" --enumerate
```

If you use `gatttool`, get the badge address from the organizer and run these commands instead.

```bash
read -rp 'Badge Bluetooth address: ' TARGET
gatttool -b "$TARGET" --characteristics
```

Match each challenge UUID to its **value handle**. Use this handle after `-a`. The handle can change between builds. In the commands below, you can replace `gatttool` with `gratttool`.

### Read a characteristic

```bash
read -rp 'Value handle (0x followed by hex digits): ' HANDLE
gatttool -b "$TARGET" --char-read -a "$HANDLE" | cut -d: -f2 | xxd -r -p
printf '\n'
```

### Write a value

Choose one input format for the write.

For ASCII text, run these two commands.

```bash
read -rp 'Text: ' TEXT
HEX=$(printf '%s' "$TEXT" | xxd -p -c 256)
```

For raw bytes, enter two hex digits per byte without spaces or a prefix.

```bash
read -rp 'Hex bytes: ' HEX
```

Send the write request. If the challenge asks you to listen, append `--listen` to this command before running it. Press Ctrl+C after the last message.

```bash
read -rp 'Destination value handle: ' HANDLE
gatttool -b "$TARGET" --char-write-req -a "$HANDLE" -n "$HEX"
```

### Submit a flag

Use the value handle for UUID `0xff02`. Enter the raw flag without the CTFd wrapper.

```bash
read -rp 'Value handle for 0xff02: ' SUBMIT
read -rp 'Raw flag: ' FLAG
gatttool -b "$TARGET" --char-write-req -a "$SUBMIT" -n "$(printf '%s' "$FLAG" | xxd -p -c 256)"
```

</details>

<details name="toolkit">
<summary><strong>WAMBLE</strong> <span>Windows / macOS</span></summary>

### Find your board

With WAMBLE installed, open PowerShell or Terminal. Allow Bluetooth access if prompted.

```
wamble doctor
wamble scan -n M0DUL0CTF
```

On Windows, match the printed address. On macOS, the scan shows a local UUID. Ask the crew to briefly switch your board off and on, then scan again to confirm which entry returns. Replace `BOARD_ID` with the identifier from **your** scan.

```
wamble gatt "BOARD_ID"
```

### At the WAMBLE prompt

Run `characteristics` to list UUIDs and handles. Replace `HANDLE` with the handle shown for your challenge. Run only the commands you need.

- Read with `read HANDLE`.
- If the task asks you to listen, run `notify HANDLE` or `indicate HANDLE` **before writing**. Keep the same connection open.
- Send text with `write-req HANDLE "TEXT"`. Keep the quotes, even for digits.
- Send bytes with `write-req HANDLE HEX`. Use pairs of hex digits without quotes or spaces.
- `write-req` waits for a response. Wait for it to finish before reading back. After the last update, stop listening with `unnotify HANDLE`.

### Submit to the board

Replace `VALUE` with your raw flag. Here `ff02` and `ff01` are UUID fragments. A leading `0x` tells WAMBLE to look for a handle.

```
write-req ff02 "VALUE"
read ff01
```

Use `help` for more commands and `quit` to disconnect. If your OS cannot perform a required operation, ask the crew about Linux and BlueZ.

</details>

<details name="toolkit">
<summary><strong>WHAD Framework</strong> <span>Compatible BLE adapter</span></summary>

### Open the central shell

Run `whadup` to list your interfaces. Choose one that supports BLE central mode. Replace `INTERFACE` with its name, for example `hci0` on Linux.

```
wble-central -i INTERFACE interactive
```

At the prompt, replace `BOARD_ADDRESS` with the Bluetooth address on your station label. Use the **value handle** shown by `profile` for each UUID.

```
connect BOARD_ADDRESS
profile
```

### At the WHAD prompt

- Read with `read HANDLE`.
- For notifications or indications, run `sub HANDLE` **before writing**. Stay connected until the last message.
- Send text with `write HANDLE "TEXT"`.
- Send bytes with `write HANDLE hex 41 42`. Replace the two example bytes with your own.
- When a response is required, use `write` and wait for it to finish before reading back. `writecmd` skips the response.
- After the last update, stop listening with `unsub HANDLE`.

### Submit to the board

Replace `SUBMIT_HANDLE` with the value handle for `0xff02`, `SCORE_HANDLE` with the one for `0xff01`, and `VALUE` with your raw flag.

```
write SUBMIT_HANDLE "VALUE"
read SCORE_HANDLE
```

Use `disconnect` to release the board. See the [WHAD central shell reference](https://whad.readthedocs.io/en/stable/cli/ble/ble-central.html) for more commands.

</details>

## Submit to CTFd

After sending the raw flag to the board, open the matching challenge and enter `M0DUL0CTF{VALUE}`. Replace `VALUE` with the exact raw flag and keep the braces. Only CTFd submissions count toward the leaderboard.

**Long flags.** For more than 20 bytes, use a client that supports long writes or negotiate an ATT MTU at least three bytes larger than the flag. Read UUID `0xff01` to check the shared board score. Disconnect when your turn ends.
