// Where the presenter is in a photo, as macOS sees it (a grey PNG).   osascript -l JavaScript person_mask.js in.png out.png
ObjC.import("Vision"); ObjC.import("CoreImage"); ObjC.import("AppKit");
function run([from, to]) {
  const ask = $.VNGeneratePersonSegmentationRequest.alloc.init;
  ask.qualityLevel = 0; // accurate
  ask.outputPixelFormat = 0x4c303038; // one byte a pixel, "L008"
  const error = Ref(), photo = $.NSURL.fileURLWithPath(from);
  const done = $.VNImageRequestHandler.alloc.initWithURLOptions(photo, $()).performRequestsError($([ask]), error);
  if (!done || !ask.results.count) throw new Error("no mask");
  const size = $.CIImage.imageWithContentsOfURL(photo).extent.size;
  let mask = $.CIImage.imageWithCVPixelBuffer(ask.results.objectAtIndex(0).pixelBuffer);
  mask = mask.imageByApplyingTransform($.CGAffineTransformMakeScale(size.width / mask.extent.size.width, size.height / mask.extent.size.height));
  const png = $.NSBitmapImageRep.alloc.initWithCIImage(mask).representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $());
  if (!png.writeToFileAtomically(to, true)) throw new Error("not written");
}
