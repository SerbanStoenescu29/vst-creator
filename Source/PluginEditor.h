#pragma once

#include <JuceHeader.h>
#include "PluginProcessor.h"

class VstAiDemoAudioProcessorEditor final : public juce::AudioProcessorEditor
{
public:
    explicit VstAiDemoAudioProcessorEditor(VstAiDemoAudioProcessor&);
    ~VstAiDemoAudioProcessorEditor() override = default;

    void paint(juce::Graphics&) override;
    void resized() override;

private:
    VstAiDemoAudioProcessor& processor;
    
    // Delay section
    juce::Label delayLabel;
    juce::Slider delayTimeKnob;
    juce::Label delayTimeLabel;
    juce::Label delayTimeValue;
    std::unique_ptr<juce::AudioProcessorValueTreeState::SliderAttachment> delayTimeAttachment;
    
    juce::Slider delayFeedbackKnob;
    juce::Label delayFeedbackLabel;
    juce::Label delayFeedbackValue;
    std::unique_ptr<juce::AudioProcessorValueTreeState::SliderAttachment> delayFeedbackAttachment;
    
    juce::Slider delayMixKnob;
    juce::Label delayMixLabel;
    juce::Label delayMixValue;
    std::unique_ptr<juce::AudioProcessorValueTreeState::SliderAttachment> delayMixAttachment;
    
    // Reverb section
    juce::Label reverbLabel;
    juce::Slider reverbRoomSizeKnob;
    juce::Label reverbRoomSizeLabel;
    juce::Label reverbRoomSizeValue;
    std::unique_ptr<juce::AudioProcessorValueTreeState::SliderAttachment> reverbRoomSizeAttachment;
    
    juce::Slider reverbDampingKnob;
    juce::Label reverbDampingLabel;
    juce::Label reverbDampingValue;
    std::unique_ptr<juce::AudioProcessorValueTreeState::SliderAttachment> reverbDampingAttachment;
    
    juce::Slider reverbMixKnob;
    juce::Label reverbMixLabel;
    juce::Label reverbMixValue;
    std::unique_ptr<juce::AudioProcessorValueTreeState::SliderAttachment> reverbMixAttachment;

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR(VstAiDemoAudioProcessorEditor)
};
