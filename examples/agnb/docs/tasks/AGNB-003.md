# AGNB-003 Optional sector alignment for image DATA

The AGNB writer can align selected images and the assembly API can validate
their headers for direct streaming. The Earth fixture preserves all original
pixels. Smith confirmed that the updated API passed hardware testing on the
Olimex on 2026-11-26.

Smith approved the 0.4 contract and asked for implementation, tests and an
artifact handoff in thread `019fc0a7-f33a-7160-a663-427af9394e01`, human
message `01a218c1-6daa-7fc2-b841-24608d81d4d7`.

- AGNB-003-001 [x] Implement and document the optional canonical JUNK chunk in
  the image writer, host viewer and shared assembly API. The image harness now
  imports the shared API.

- AGNB-003-002 [x] Assemble the image harness and verify compatibility on the
  host. All six image tests and nine plain-buffer tests passed. The 250-record
  default output was byte-identical to the checkout's previous writer. Host
  tests cover zero-length and maximum-length JUNK plus malformed framing,
  bounds, content and version cases. The target parser was assembled.

- AGNB-003-003 [x] Verify the separate
  `images/container/tgt/earth-aligned-0.4/earth.agnb` fixture. It is 918,016
  bytes with 917,504 unchanged pixel bytes starting at offset 512. SHA-256
  `13be5a719c649e0852e7148a57cb653da7748752a549e652f07bfe679217292b`.
  Original control SHA-256
  `abf3e8355be3e90eca77c8dd22606d26626e8f64c6e0204743325c9a2cae35ee`.

- AGNB-003-004 [x] Hardware acceptance. Smith reported that the updated AGNB
  API passed Olimex testing and approved committing and pushing the changes.

Nurples owns the consumer integration and runtime measurements. Its streaming
loop can use the API-owned FIL after `agnb_open_image_stream` and
`agnb_read_image_record` succeed.
