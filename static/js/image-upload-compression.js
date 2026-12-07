(function () {
  "use strict";

  var maxDimension = 2560;
  var compressAboveBytes = 512 * 1024;
  var activeJobs = new WeakMap();

  function formatBytes(bytes) {
    if (bytes < 1024 * 1024) return Math.max(1, Math.round(bytes / 1024)) + " KB";
    return (bytes / (1024 * 1024)).toFixed(1) + " MB";
  }

  function statusFor(input) {
    var status = input.parentElement.querySelector("[data-image-compression-status]");
    if (!status) {
      status = document.createElement("p");
      status.dataset.imageCompressionStatus = "true";
      status.className = "mt-2 text-xs font-semibold text-slate-600";
      status.setAttribute("role", "status");
      status.setAttribute("aria-live", "polite");
      input.insertAdjacentElement("afterend", status);
    }
    return status;
  }

  function canvasBlob(canvas, type, quality) {
    return new Promise(function (resolve) {
      canvas.toBlob(resolve, type, quality);
    });
  }

  async function compressImage(file) {
    if (!window.createImageBitmap || !["image/jpeg", "image/png"].includes(file.type)) {
      return file;
    }

    var bitmap;
    try {
      bitmap = await createImageBitmap(file);
    } catch (_error) {
      return file;
    }

    var longestSide = Math.max(bitmap.width, bitmap.height);
    if (file.size <= compressAboveBytes && longestSide <= maxDimension) {
      bitmap.close();
      return file;
    }

    var scale = Math.min(1, maxDimension / longestSide);
    var canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));

    var context = canvas.getContext("2d", { alpha: file.type === "image/png" });
    if (!context) {
      bitmap.close();
      return file;
    }
    context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    bitmap.close();

    var blob = await canvasBlob(canvas, file.type, file.type === "image/jpeg" ? 0.86 : undefined);
    if (!blob || blob.size >= file.size) return file;

    return new File([blob], file.name, {
      type: file.type,
      lastModified: file.lastModified,
    });
  }

  function announce(input, message) {
    statusFor(input).textContent = message;
  }

  async function processInput(input) {
    var originalFiles = Array.from(input.files || []);
    if (!originalFiles.length) {
      delete input.dataset.imageCompressionPending;
      statusFor(input).textContent = "";
      return;
    }
    var imageFiles = originalFiles.filter(function (file) {
      return file.type === "image/jpeg" || file.type === "image/png";
    });
    if (!imageFiles.length) {
      delete input.dataset.imageCompressionPending;
      return;
    }

    var totalBefore = 0;
    var totalAfter = 0;
    var changedCount = 0;
    var outputFiles = [];

    for (var i = 0; i < originalFiles.length; i += 1) {
      var original = originalFiles[i];
      var optimized = await compressImage(original);
      outputFiles.push(optimized);
      if (original.type === "image/jpeg" || original.type === "image/png") {
        totalBefore += original.size;
        totalAfter += optimized.size;
        if (optimized !== original) changedCount += 1;
      }
    }

    if (changedCount > 0) {
      try {
        var transfer = new DataTransfer();
        outputFiles.forEach(function (file) { transfer.items.add(file); });
        input.files = transfer.files;
      } catch (_error) {
        // If the browser cannot replace FileList, keep the original selection.
        totalAfter = totalBefore;
        changedCount = 0;
      }
    }

    delete input.dataset.imageCompressionPending;
    activeJobs.delete(input);

    if (changedCount > 0 && totalAfter < totalBefore) {
      announce(input, "Image upload optimized: " + formatBytes(totalBefore) + " reduced to " + formatBytes(totalAfter) + ".");
    } else {
      announce(input, "Image ready. The original file will be uploaded at its current size.");
    }

    var completedEvent = new Event("change", { bubbles: true });
    completedEvent.imageCompressionCompleted = true;
    input.dispatchEvent(completedEvent);
  }

  document.addEventListener("change", function (event) {
    var input = event.target;
    if (!(input instanceof HTMLInputElement) || !input.matches("input[type='file'][data-compress-images]")) return;
    if (event.imageCompressionCompleted || !input.files || !input.files.length) return;
    var hasCompressibleImage = Array.from(input.files).some(function (file) {
      return file.type === "image/jpeg" || file.type === "image/png";
    });
    if (!hasCompressibleImage) return;

    input.dataset.imageCompressionPending = "true";
    input.disabled = true;
    announce(input, "Preparing image upload…");
    var job = Promise.resolve()
      .then(function () { return processInput(input); })
      .catch(function () {
        delete input.dataset.imageCompressionPending;
        announce(input, "Image compression was unavailable. The original file will be uploaded.");
        var completedEvent = new Event("change", { bubbles: true });
        completedEvent.imageCompressionCompleted = true;
        input.dispatchEvent(completedEvent);
      })
      .finally(function () {
        input.disabled = false;
        activeJobs.delete(input);
      });
    activeJobs.set(input, job);
  }, true);

  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!(form instanceof HTMLFormElement)) return;
    if (form.dataset.waitingForImageCompression === "true") {
      event.preventDefault();
      event.stopPropagation();
      return;
    }

    var pendingJobs = Array.from(form.querySelectorAll("input[type='file'][data-compress-images]"))
      .map(function (input) { return activeJobs.get(input); })
      .filter(Boolean);
    if (!pendingJobs.length) return;

    event.preventDefault();
    event.stopPropagation();
    form.dataset.waitingForImageCompression = "true";
    var submitter = event.submitter;
    Promise.all(pendingJobs).finally(function () {
      delete form.dataset.waitingForImageCompression;
      if (form.isConnected) form.requestSubmit(submitter || undefined);
    });
  }, true);
})();
