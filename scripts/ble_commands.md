# M0DUL0CTF commands

Use only your assigned `M0DUL0CTF` badge. Run these commands in the same Bash terminal. You need BlueZ, `xxd` and either `gratttool` or `gatttool`.

## Choose your badge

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

## Read a characteristic

```bash
read -rp 'Value handle (0x followed by hex digits): ' HANDLE
gatttool -b "$TARGET" --char-read -a "$HANDLE" | cut -d: -f2 | xxd -r -p
printf '\n'
```

## Write a value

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

## Submit a flag

Use the value handle for UUID `0xff02`. Enter the raw flag without the CTFd wrapper.

```bash
read -rp 'Value handle for 0xff02: ' SUBMIT
read -rp 'Raw flag: ' FLAG
gatttool -b "$TARGET" --char-write-req -a "$SUBMIT" -n "$(printf '%s' "$FLAG" | xxd -p -c 256)"
```

For a flag longer than 20 bytes, use a client that supports long writes or negotiate an ATT MTU of at least the flag length plus three bytes. Read UUID `0xff01` to check the badge score.

In CTFd, open the matching challenge and submit `M0DUL0CTF{VALUE}`. Replace `VALUE` with the exact raw flag. The badge score and the CTFd score are separate.
