    .assume adl=1   
    .org 0x040000    

    jp start       

    .align 64      
    .db "MOS"       
    .db 00h         
    .db 01h

start:              
    push af
    push bc
    push de
    push ix
    push iy

    ; jp temp
    call init
    call main

exit:
    pop iy 
    pop ix
    pop de
    pop bc
    pop af
    ld hl,0

    ret 

    include "mos_api.inc"
    include "macros.inc" ; needs to be above any other includes that use these macros
    include "../../../../api/agnb_api.inc"
    include "input.inc"
    include "images.inc"
    include "timer.inc"
    include "includes.inc"
    include "../../../../audio/src/asm/vdu_sound.inc" ; resolves the shared API's audio dependency
    include "debug.inc" ; TODO: for application testing only, remove for production
    include "functions.inc" ; TODO: contains dependencies of debug.inc. may not be required for production
    include "maths.inc" ; TODO: contains dependencies of functions.inc. may not be required for production

init:
; set screen mode
    ; ld a,0 ; 640x480x16 single-buffered
    ; ld a,19 ; 1024x768x4 single-buffered
    ; ld a,8 ; 320x240x64 single-buffered
    ld a,20 ; 512x384x64 single-buffered
    ; ld a,23 ; 512x384x2 single-buffered
    call vdu_set_screen_mode

; set screen scaling and background colors
    ld hl,@beg
    ld bc,@end-@beg
    rst.lil $18
    jp @end
@beg:
;   VDU 23, 0, &C0, 0: Normal coordinates
    db 23,0,$C0,0
;   VDU 17, color : set text background color
    db 17,12+128 ; blue
;   VDU 18, color : set gfx background color
    db 18,0,12+128 ; blue
@end:
    call cursor_off
    call vdu_cls

; initialize main loop timer
main_loop_timer_reset: equ 60 ; 120ths of a second
    ld hl,main_loop_timer_reset
    call tmr_main_loop_set
    call tmr_slideshow_set
    ret ; init

main:
; Preload and finalize every image in the container before entering the same
; slideshow loop used by the loose-file harness. Load it twice deliberately:
; the second traversal is the regression test for per-open reader-state reset.
    call agnb_load_images
    jp nz,main_end
    call agnb_load_images
    jp nz,main_end
    ld de, 0
    jp rendbmp

mainloop:
    call reset_keys

waitloop:
    call set_keys
    call tmr_main_loop_get
    jp z, do_input
    jp m, do_input
    jp waitloop

rendbmp:
; test de for wraparound
    ld hl,0
    xor a ; clear carry
    sbc hl,de
    jp z,@not_neg
    jp m,@not_neg
    ld de,num_images-1
    jp @load_image
@not_neg:
    ld hl,num_images-1
    xor a ; clear carry
    sbc hl,de
    jp p,@load_image
    ld de,0
@load_image:
    ld (current_image_index),de
; Select the exact manifest-supplied bufferId for this image. The table is
; generated independently of record order; the application does not derive IDs.
    push de
    pop hl
    add hl,hl
    ld de,image_bufferIds
    add hl,de
    ld hl,(hl)
    dec hl
    inc.s hl ; preserve the u16 bufferId and clear HLU
    call vdu_buff_select

; plot image
    call vdu_cls
    ld bc,0 ; x
    ld de,0 ; y
    call vdu_plot_bmp

no_move:
    ld hl,main_loop_timer_reset
    call tmr_main_loop_set
    jp mainloop

main_end:
; exit program gracefully
    xor a ; 640x480x16 single-buffered
    call vdu_set_screen_mode
    ld a,1 ; scaling on
    call vdu_set_scaling
    call cursor_on
    ret

; load to onboard 8k sram
filedata: equ 0xB7E000
