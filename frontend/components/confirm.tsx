"use client";

import { type RefObject, useId } from "react";

type Props = {
  dialog: RefObject<HTMLDialogElement | null>; // open it with dialog.current?.showModal()
  title: string;
  text: string;
  button: string;
  onConfirm: () => void;
};

/** Asks before something is deleted. The safe button has the focus, so pressing Enter by mistake does no harm. */
export function Confirm({ dialog, title, text, button, onConfirm }: Props) {
  const id = useId();
  const close = () => dialog.current?.close();
  return (
    <dialog
      ref={dialog}
      aria-labelledby={id}
      className="m-auto w-full max-w-md rounded-2xl border border-line bg-desk p-7 text-ink shadow-[0_30px_80px_rgb(0_0_0/0.5)] backdrop:bg-black/60 appear"
    >
      <h2 id={id} className="text-2xl leading-snug wrap-anywhere">{title}</h2>
      <p className="mt-2 text-soft">{text}</p>
      <div className="mt-6 flex justify-end gap-2">
        <button className="button-line" onClick={close} autoFocus>Keep it</button>
        <button
          className="button-danger"
          onClick={() => {
            close();
            onConfirm();
          }}
        >
          {button}
        </button>
      </div>
    </dialog>
  );
}
