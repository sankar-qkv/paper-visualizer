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
      className="m-auto w-full max-w-md rounded-xl border border-line bg-sheet p-6 backdrop:bg-ink/40"
    >
      <h2 id={id} className="text-xl wrap-anywhere">{title}</h2>
      <p className="mt-2 text-soft">{text}</p>
      <div className="mt-6 flex justify-end gap-2">
        <button className="button-quiet" onClick={close} autoFocus>Keep it</button>
        <button
          className="button bg-wrong hover:bg-wrong/85"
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
